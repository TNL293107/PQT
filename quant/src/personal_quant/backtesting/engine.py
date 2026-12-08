"""The backtester: a long-only replay under Vietnamese market rules (ADR-039).

A strategy's target weights at the close of rebalance session t are filled at
the open of t+1, the next session of the dataset, under the ADR's rules: lots
of 100 (3), the band lock judged on raw prices (4), ADR-037's costs per leg
(5), a participation cap on t's volume (6), the adjusted series as the only
valuation (7), the universe exit inside the spell (8) and T+2 settlement, usable
from the open of f+3 (2). Each run is a U9 trial (10).

The ledger holds **adjusted** shares, so a holding is valued on the adjusted
series and an ex-date moves nothing (rule 7). An order is sized and lotted in
**raw** shares at its fill bar, the shares the exchange trades, and converted:
raw = adjusted x ``price_factor``. Cash moves by raw shares x raw price, which
equals adjusted shares x adjusted price.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_FLOOR, Decimal
from typing import Literal

from personal_quant.analytics.calibration import CostModel
from personal_quant.backtesting.costs import LegCosts
from personal_quant.backtesting.venue import Band, VenueRules, reference_price, venue_rules
from personal_quant.research.experiments import RunRecord
from personal_quant.research.history import PointInTimeHistory
from personal_quant.research.protocols import Bar, Dataset, Lookback, PeriodReturn

__all__ = [
    "STRATEGY",
    "BacktestConfig",
    "BacktestResult",
    "Trade",
    "experiment_name",
    "run_backtest",
]

STRATEGY = "backtest"
"""The U9 strategy every backtest run records (ADR-039 rule 10)."""

_FIXED_TARGETS = "fixed_targets"
"""The constructor named in the experiment when the run is given weights, not a constructor."""

_TOLERANCE = 1e-9

_EXPERIMENT_NAME = re.compile(r"[a-z0-9][a-z0-9_\-./]{0,127}")
"""The Domain's experiment alphabet (``Experiment.cs``; the worker's ``_EXPERIMENT``)."""

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")

Side = Literal["buy", "sell"]
Reason = Literal["lot", "cap", "lock", "t2_deferral", "cash"]
Weigh = Callable[[PointInTimeHistory], Mapping[str, float]]


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """What a run is given besides the dataset and the targets.

    ``participation`` is a fraction of the signal session's volume (rule 6);
    ``lot`` 1 turns lots off, as the frictionless reconciliation does.
    """

    costs: CostModel
    participation: float
    initial_capital: Decimal
    lot: int = 100


@dataclass(frozen=True, slots=True)
class Trade:
    """One order at one session: what was wanted, what filled, and why they differ.

    The log is in exchange terms: quantities are raw shares at the fill bar and
    ``price`` the raw fill price. ``adjusted_quantity`` and ``adjusted_price``
    are the filled quantity and the price on the adjusted series the ledger
    keeps, for audit; their product equals ``filled_quantity x price``.
    ``reason`` is the last constraint that cut the order, or ``None`` when it
    filled in full. A deferred order is logged at each session it could not fill.
    """

    session: date
    instrument_id: str
    side: Side
    target_quantity: Decimal
    filled_quantity: Decimal
    price: Decimal
    adjusted_quantity: Decimal
    adjusted_price: Decimal
    reason: Reason | None = None
    flags: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class BacktestResult:
    """A run's trade log, equity curve, per-period returns, final cash and U9 record."""

    trades: list[Trade]
    equity: dict[date, Decimal]
    period_returns: list[PeriodReturn]
    cash: Decimal
    run: RunRecord


@dataclass(slots=True)
class _Order:
    """An order kept as its sizing inputs, turned into raw shares at the bar it fills on.

    Sizing is done on raw prices directly (Lead, HIGH-NEW): the target is
    ``floor(budget / raw open)`` with the raw open the placement bar's adjusted
    open over the fill bar's ``price_factor``. At the placement bar that is the
    raw open itself; across an ex-date it is that open restated (revision 3),
    so a deferred order keeps its size without a round trip through a factor.
    """

    side: Side
    instrument_id: str
    budget: Decimal  # weight x equity at the placement bar's open, VND
    placed_open: Decimal  # the placement bar's adjusted open
    held: Decimal  # raw shares held when the order was placed
    held_factor: Decimal  # the price_factor ``held`` is counted at
    exit: bool  # sell the whole holding, whatever it is at the fill
    due: int  # session index from which T+2 lets it fill
    lot: Decimal  # the lot, in raw shares


@dataclass(frozen=True, slots=True)
class _Lot:
    """A batch of shares as the exchange counts them: raw, at the factor they were bought at."""

    raw: Decimal
    factor: Decimal
    usable: int  # session index from which T+2 lets it be sold

    def raw_at(self, factor: Decimal) -> Decimal:
        """The batch in raw shares at another factor: multiplied first, exact when unchanged."""
        return self.raw if factor == self.factor else self.raw * factor / self.factor


@dataclass(slots=True)
class _Book:
    """Cash and holdings, with what T+2 has not yet released.

    Holdings are kept in raw shares with the factor they were bought at, not as
    adjusted shares (raw / factor): converting back would round-trip through a
    division at 28 digits and floor 100 shares to 99.99...9 (HIGH-NEW). The
    adjusted quantity is ``raw / factor``, and valuation multiplies first.
    """

    settled: Decimal
    pending: list[tuple[Decimal, int]] = field(default_factory=list)  # (cash, usable from)
    holdings: dict[str, list[_Lot]] = field(default_factory=dict)

    def release(self, index: int) -> None:
        self.settled += sum((cash for cash, usable in self.pending if usable <= index), Decimal(0))
        self.pending = [(cash, usable) for cash, usable in self.pending if usable > index]

    def cash(self) -> Decimal:
        return self.settled + sum((cash for cash, _ in self.pending), Decimal(0))

    def held_raw(self, name: str, factor: Decimal, index: int | None = None) -> Decimal:
        """Raw shares of ``name`` at ``factor``; only those sellable at ``index`` if given."""
        return sum(
            (
                lot.raw_at(factor)
                for lot in self.holdings.get(name, ())
                if index is None or lot.usable <= index
            ),
            Decimal(0),
        )

    def value(self, name: str, adjusted_price: Decimal) -> Decimal:
        """The holding marked at an adjusted price: raw x price / factor, multiplied first."""
        return sum(
            (lot.raw * adjusted_price / lot.factor for lot in self.holdings.get(name, ())),
            Decimal(0),
        )

    def usable_cash(self, index: int) -> Decimal:
        return self.settled + sum(
            (cash for cash, usable in self.pending if usable <= index), Decimal(0)
        )

    def credit(self, cash: Decimal, usable: int, index: int) -> None:
        if usable <= index:
            self.settled += cash
        else:
            self.pending.append((cash, usable))

    def add(self, name: str, raw: Decimal, factor: Decimal, usable: int) -> None:
        self.holdings.setdefault(name, []).append(_Lot(raw, factor, usable))

    def take(self, name: str, raw: Decimal, factor: Decimal) -> None:
        # Oldest first, in raw shares at ``factor``; the caller has checked they suffice.
        left = raw
        kept: list[_Lot] = []

        for lot in sorted(self.holdings.get(name, ()), key=lambda batch: batch.usable):
            here = lot.raw_at(factor)
            used = min(here, left)
            left -= used

            if here - used > 0:
                kept.append(_Lot(here - used, factor, lot.usable))

        self.holdings[name] = kept

        if not kept:
            del self.holdings[name]


def run_backtest(
    dataset: Dataset,
    targets: Mapping[date, Mapping[str, float]] | Weigh,
    config: BacktestConfig,
    *,
    settle_days: int = 3,
    rebalances: Sequence[date] | None = None,
    lookback: Lookback | None = None,
    strategy: str | None = None,
    constructor: str | None = None,
) -> BacktestResult:
    """Replay target weights over one dataset build (ADR-039).

    Args:
        dataset: The verified dataset build; the live database is never read.
        targets: Target weights by rebalance session, or a function called at
            each of ``rebalances`` with a history cut at that session (rule 1).
        config: Costs, participation, initial capital and lot.
        settle_days: Sessions after a fill before its shares and cash are
            usable; 3 is the open of f+3 (rule 2), 0 turns T+2 off.
        rebalances: The sessions a weight function is called at.
        lookback: The weight function's lookback.
        strategy: The strategy's name for the run's parameters.
        constructor: The portfolio constructor's name for the run's parameters.

    Returns:
        The trade log, the equity curve, the per-period returns and the run.

    Raises:
        ValueError: A weight function comes without a constructor, the
            experiment name is outside the Domain's alphabet, a cost figure is
            ``None`` or negative, a rebalance is not a session, a
            weight is negative, weights sum above 1, or a name is not a
            member at its rebalance.
        UnsupportedVenueError: The dataset holds a name not listed on HOSE
            (rule 3); a ``ValueError``.
        LookAheadError: A weight function read a bar after its rebalance.
    """
    started = datetime.now(UTC)

    if callable(targets) and constructor is None:
        raise ValueError(
            "A weight function needs a constructor: the experiment is named by it (rule 10)."
        )

    experiment = experiment_name(dataset.manifest.dataset_id, constructor)
    legs = LegCosts.of(config.costs)
    rules = _venue(dataset)
    sessions = list(dataset.sessions)
    index_of = {session: index for index, session in enumerate(sessions)}
    plan = _plan(dataset, targets, rebalances, lookback, index_of)

    book = _Book(settled=config.initial_capital)
    trades: list[Trade] = []
    equity: dict[date, Decimal] = {}
    marks: dict[str, Decimal] = {}  # last adjusted close per held name
    opens: list[tuple[date, Decimal]] = []  # (fill session, equity at its open before trading)
    pending: list[_Order] = []

    for i, session in enumerate(sessions):
        book.release(i)
        bars = {name: dataset.bars_of(name).get(session) for name in book.holdings}

        if i - 1 in plan:
            value = _value(book, bars, marks, open_=True)
            opens.append((session, value))
            pending = _orders(dataset, plan[i - 1], i, sessions, book, value, config)

        leaving = _leavers(dataset, sessions, i, book)
        pending = [order for order in pending if order.instrument_id not in leaving]
        _exits(dataset, sessions, i, leaving, book, trades, config, legs, rules, settle_days)

        pending = _fill(
            dataset, sessions, i, pending, book, trades, config, legs, rules, settle_days
        )

        for name in list(book.holdings):
            bar = dataset.bars_of(name).get(session)

            if bar is not None:
                marks[name] = bar.close

        equity[session] = _plain(
            book.cash()
            + sum(
                (book.value(name, marks.get(name, Decimal(0))) for name in book.holdings),
                Decimal(0),
            )
        )

    period_returns = _periods(opens, sessions, equity)
    parameters = _parameters(
        targets, config, settle_days, rebalances, lookback, strategy, constructor
    )
    manifest = dataset.manifest
    final = equity[sessions[-1]] if sessions else config.initial_capital

    run = RunRecord(
        experiment=experiment,
        strategy=STRATEGY,
        universe_code=manifest.universe_code,
        universe_as_of=None
        if manifest.universe_as_of is None
        else manifest.universe_as_of.isoformat(),
        membership=manifest.membership,
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        schema_version=manifest.schema_version,
        content_hash=manifest.content_hash,
        factor_version=str(parameters["strategy"]),
        parameters=parameters,
        metrics={
            "final_equity": float(final),
            "total_return": float(final / config.initial_capital - 1),
            "trades": float(sum(1 for t in trades if t.filled_quantity > 0)),
            "periods": float(len(period_returns)),
        },
        started_at=started,
        finished_at=datetime.now(UTC),
    )

    return BacktestResult(trades, equity, period_returns, _plain(book.cash()), run)


def experiment_name(dataset_id: str, constructor: str | None) -> str:
    """The U9 experiment a backtest is a trial of: ``backtest/{dataset_id}/{constructor}``.

    Rule 10's "its own experiment", made concrete by Lead decision C (revision
    3): one per dataset and portfolio constructor. A changed cost, cap or
    capital is a new trial of it, told apart by its ``params`` hash, so
    ``trial_count`` counts every configuration tried; a changed constructor is
    another experiment. The constructor is written in lower snake_case
    (``TopQuantile`` is ``top_quantile``); a run given fixed weights rather than
    a constructor is named ``fixed_targets``.

    Raises:
        ValueError: The name is outside the Domain's experiment alphabet
            (``Experiment.cs``, the worker's ``_EXPERIMENT``).
    """
    name = f"{STRATEGY}/{dataset_id}/{_snake(constructor or _FIXED_TARGETS)}"

    if _EXPERIMENT_NAME.fullmatch(name) is None:
        raise ValueError(
            f"The experiment name {name!r} is not one the Domain accepts: lower-case letters, "
            "digits and _ - . / only, at most 128 characters."
        )

    return name


def _snake(name: str) -> str:
    """``TopQuantile`` -> ``top_quantile``, ``HTTPServer`` -> ``http_server``."""
    return _CAMEL_BOUNDARY.sub("_", name).lower()


def _plan(
    dataset: Dataset,
    targets: Mapping[date, Mapping[str, float]] | Weigh,
    rebalances: Sequence[date] | None,
    lookback: Lookback | None,
    index_of: Mapping[date, int],
) -> dict[int, Mapping[str, float]]:
    """Resolve the targets by rebalance session index, checked (rules 1 and 9)."""
    if callable(targets):
        if rebalances is None or lookback is None:
            raise ValueError("A weight function needs rebalances and a lookback.")

        resolved = {
            t: targets(PointInTimeHistory(dataset, t, lookback, "strategy")) for t in rebalances
        }
    else:
        resolved = dict(targets)

    plan: dict[int, Mapping[str, float]] = {}

    for t, weights in resolved.items():
        if t not in index_of:
            raise ValueError(f"Rebalance {t} is not a session of this dataset.")

        if any(weight < 0 for weight in weights.values()) or sum(weights.values()) > 1 + _TOLERANCE:
            raise ValueError(
                f"Each weight at {t} must be non-negative, and the weights sum to at most 1."
            )

        members = dataset.members_on(t)

        for name, weight in weights.items():
            if weight > 0 and name not in members:
                raise ValueError(f"{name} is not a universe member at {t}.")

        plan[index_of[t]] = weights

    return plan


def _value(
    book: _Book, bars: Mapping[str, Bar | None], marks: Mapping[str, Decimal], *, open_: bool
) -> Decimal:
    """Equity on the adjusted series: at the open, or the last close where no bar."""
    total = book.cash()

    for name in book.holdings:
        bar = bars.get(name)
        price = (bar.open if open_ else bar.close) if bar is not None else marks.get(name)
        total += book.value(name, price or Decimal(0))

    return total


def _orders(
    dataset: Dataset,
    weights: Mapping[str, float],
    i: int,
    sessions: Sequence[date],
    book: _Book,
    capital: Decimal,
    config: BacktestConfig,
) -> list[_Order]:
    """Turn target weights into orders at fill session i.

    Capital is the equity at the fill bar's open, the price the order is sized
    at, so a rebalance to unchanged weights trades nothing. An order whose raw
    size at this bar is nothing is not placed.
    """
    session = sessions[i]
    lot = Decimal(config.lot)
    orders: list[_Order] = []

    for name in sorted(set(weights) | set(book.holdings)):
        bar = dataset.bars_of(name).get(session)

        if bar is None:
            continue

        factor = bar.price_factor
        budget = Decimal(str(weights.get(name, 0.0))) * capital
        wanted_raw = _whole(budget / (bar.open / factor))
        held_raw = book.held_raw(name, factor)

        if wanted_raw == held_raw:
            continue

        side: Side = "buy" if wanted_raw > held_raw else "sell"
        exit_ = side == "sell" and wanted_raw == 0
        # Selling to a target of no raw share is a full exit: it is not lotted.
        orders.append(_Order(side, name, budget, bar.open, held_raw, factor, exit_, i, lot))

    return orders


def _sized(order: _Order, bar: Bar, book: _Book) -> Decimal:
    """The order's raw target at a fill bar, sized on raw prices directly.

    A full exit is whatever is held then: after a cash dividend the holding
    restated at today's factor may be a fractional raw count, which is sold
    whole so the cash matches the holding's value.
    """
    factor = bar.price_factor

    if order.exit:
        return book.held_raw(order.instrument_id, factor)

    wanted_raw = _whole(order.budget / (order.placed_open / factor))
    held = order.held
    held_raw = held if factor == order.held_factor else held * factor / order.held_factor
    return wanted_raw - held_raw if order.side == "buy" else held_raw - wanted_raw


def _capped(
    dataset: Dataset,
    sessions: Sequence[date],
    i: int,
    name: str,
    bar: Bar,
    target: Decimal,
    lotted: Decimal,
    config: BacktestConfig,
) -> tuple[Decimal, Reason | None]:
    """Cap a lotted order filling at session i by the volume of session i-1 (rule 6, M2).

    Session i-1 is the last whose volume is known at i's open: the signal
    session for an order filling at t+1, and f+2 for one deferred to f+3.
    The cap is in adjusted shares, converted to raw at the fill bar, then lotted.
    """
    known = dataset.bars_of(name).get(sessions[i - 1]) if i > 0 else None
    volume = Decimal(known.volume if known else 0)
    cap = _floor(
        Decimal(str(config.participation)) * volume * bar.price_factor, Decimal(config.lot)
    )

    if lotted > cap:
        return cap, "cap"

    return lotted, "lot" if lotted < target else None


def _fill(
    dataset: Dataset,
    sessions: Sequence[date],
    i: int,
    orders: list[_Order],
    book: _Book,
    trades: list[Trade],
    config: BacktestConfig,
    legs: LegCosts,
    rules: VenueRules,
    settle_days: int,
) -> list[_Order]:
    """Fill what can fill at session i's open, sells first; return the deferred orders.

    Each order is sized in raw shares at this bar, then capped by the volume
    of session i-1 (rule 6; f+2 for an order deferred to f+3, M2), then lotted.
    """
    session = sessions[i]
    deferred: list[_Order] = []

    for order in sorted(orders, key=lambda o: o.side != "sell"):
        bar = dataset.bars_of(order.instrument_id).get(session)

        if bar is None:
            continue

        raw_open = bar.open / bar.price_factor
        target = _sized(order, bar, book)

        if target <= 0:
            continue

        def log(
            filled: Decimal,
            reason: Reason | None,
            flags: frozenset[str] = frozenset(),
            *,
            order: _Order = order,
            bar: Bar = bar,
            target: Decimal = target,
            raw_open: Decimal = raw_open,
        ) -> None:
            trades.append(
                _trade(
                    session,
                    order.instrument_id,
                    order.side,
                    bar,
                    target,
                    filled,
                    raw_open,
                    reason,
                    flags,
                )
            )

        if order.due > i:
            log(Decimal(0), "t2_deferral")
            deferred.append(order)
            continue

        band = _band(dataset, sessions, i, bar, rules)

        if band is not None and _locked(order.side, raw_open, band):
            log(Decimal(0), "lock")
            continue

        flags = _flags(raw_open, bar.close / bar.price_factor, band)
        lotted = target if order.exit else _floor(target, order.lot)
        quantity, reason = _capped(
            dataset, sessions, i, order.instrument_id, bar, target, lotted, config
        )

        if order.side == "sell":
            sellable = book.held_raw(order.instrument_id, bar.price_factor, i)

            if sellable < quantity:
                # T+2: wait for the shares this sale needs (rule 2).
                order.due = _shares_due(book, order.instrument_id, quantity, bar.price_factor, i)
                log(Decimal(0), "t2_deferral")
                deferred.append(order)
                continue

            book.take(order.instrument_id, quantity, bar.price_factor)
            book.credit(quantity * raw_open * (1 - legs.sell), i + settle_days, i)
            log(quantity, reason, flags)
            continue

        cost = quantity * raw_open * (1 + legs.buy)

        if cost > book.settled:
            due = _cash_due(book, cost, i)

            if due is not None and due > i:
                # The buy needs unsettled sale cash: deferred, same size (rule 2).
                order.due = due
                log(Decimal(0), "t2_deferral")
                deferred.append(order)
                continue

            affordable = _floor(book.settled / (raw_open * (1 + legs.buy)), order.lot)
            quantity, reason = min(quantity, affordable), "cash"
            cost = quantity * raw_open * (1 + legs.buy)

        if quantity > 0:
            book.settled -= cost
            book.add(order.instrument_id, quantity, bar.price_factor, i + settle_days)

        log(quantity, reason, flags if quantity > 0 else frozenset())

    return deferred


def _trade(
    session: date,
    name: str,
    side: Side,
    bar: Bar,
    target: Decimal,
    filled: Decimal,
    raw_price: Decimal,
    reason: Reason | None = None,
    flags: frozenset[str] = frozenset(),
) -> Trade:
    """A trade in exchange terms, with its adjusted quantity and price for audit.

    Every number is a plain Decimal (200, never 2E+2). A filled raw quantity
    that is not whole is flagged ``fractional``: only a full exit after a cash
    dividend, which the adjusted ledger reinvested, can produce one.
    """
    if filled != filled.to_integral_value():
        flags = flags | {"fractional"}

    return Trade(
        session=session,
        instrument_id=name,
        side=side,
        target_quantity=_plain(target),
        filled_quantity=_plain(filled),
        price=_plain(raw_price),
        adjusted_quantity=_plain(filled / bar.price_factor),
        adjusted_price=_plain(raw_price * bar.price_factor),
        reason=reason,
        flags=flags,
    )


def _plain(value: Decimal) -> Decimal:
    """A Decimal without trailing zeros or an exponent: 2.000E+4 becomes 20000."""
    normal = value.normalize()
    return normal.quantize(Decimal(1)) if normal.as_tuple().exponent > 0 else normal  # type: ignore[operator]


def _leavers(dataset: Dataset, sessions: Sequence[date], i: int, book: _Book) -> set[str]:
    """Held names whose last member session is i (rule 8)."""
    if i + 1 >= len(sessions):
        return set()

    today, tomorrow = dataset.members_on(sessions[i]), dataset.members_on(sessions[i + 1])
    return {name for name in book.holdings if name in today and name not in tomorrow}


def _exits(
    dataset: Dataset,
    sessions: Sequence[date],
    i: int,
    leaving: set[str],
    book: _Book,
    trades: list[Trade],
    config: BacktestConfig,
    legs: LegCosts,
    rules: VenueRules,
    settle_days: int,
) -> None:
    """Sell leavers inside their last member session (rule 8).

    At the open when the removal was announced strictly before the session;
    whatever the lock, the cap or a late notice leaves closes at the close,
    net of sell costs, flagged ``close_fill``.
    """
    session = sessions[i]

    for name in sorted(leaving):
        bar = dataset.bars_of(name).get(session)

        if bar is None:
            continue

        raw_open, raw_close = bar.open / bar.price_factor, bar.close / bar.price_factor
        held = book.held_raw(name, bar.price_factor)

        if _announced(dataset, name, session):
            band = _band(dataset, sessions, i, bar, rules)

            if band is not None and _locked("sell", raw_open, band):
                trades.append(
                    _trade(session, name, "sell", bar, held, Decimal(0), raw_open, "lock")
                )
            else:
                quantity, reason = _capped(dataset, sessions, i, name, bar, held, held, config)

                if quantity > 0:
                    book.take(name, quantity, bar.price_factor)
                    book.credit(quantity * raw_open * (1 - legs.sell), i + settle_days, i)
                    trades.append(
                        _trade(
                            session,
                            name,
                            "sell",
                            bar,
                            held,
                            quantity,
                            raw_open,
                            reason,
                            _flags(raw_open, raw_close, band),
                        )
                    )

        rest = book.held_raw(name, bar.price_factor)

        if rest > 0:
            book.holdings.pop(name)
            book.credit(rest * raw_close * (1 - legs.sell), i + settle_days, i)
            trades.append(
                _trade(
                    session,
                    name,
                    "sell",
                    bar,
                    rest,
                    rest,
                    raw_close,
                    None,
                    frozenset({"close_fill"}),
                )
            )


def _announced(dataset: Dataset, name: str, session: date) -> bool:
    """Whether the removal ending ``session``'s spell was announced strictly before it."""
    for instrument in dataset.manifest.instruments:
        if instrument.instrument_id == name:
            for spell in instrument.spells or ():
                if spell.includes(session):
                    notice = spell.removal_announced_on
                    return notice is not None and notice < session

    return False


def _venue(dataset: Dataset) -> VenueRules:
    """The one venue v1 trades; a dataset holding any other is refused (rule 3, decision B).

    The manifest gives each instrument one exchange, at the as-of: a name that
    left HOSE inside the window is not detectable from it (a known limit).
    """
    for instrument in dataset.manifest.instruments:
        venue_rules(instrument.exchange)

    return venue_rules("HOSE")


def _band(
    dataset: Dataset, sessions: Sequence[date], i: int, bar: Bar, rules: VenueRules
) -> Band | None:
    """The raw band of session i, or ``None`` with no previous close.

    The reference is the previous close restated in today's raw terms (the
    adjusted close over today's factor), rounded to the tick: on an ex-date
    that is the entitlement-restated reference, otherwise the raw close itself.
    """
    previous = dataset.bars_of(bar.instrument_id).get(sessions[i - 1]) if i > 0 else None

    if previous is None:
        return None

    return rules.band(reference_price(previous.close, bar.price_factor, rules))


def _locked(side: Side, raw_open: Decimal, band: Band) -> bool:
    """A buy at the ceiling or a sell at the floor, "at" meaning within one tick (rule 4)."""
    return band.at_ceiling(raw_open) if side == "buy" else band.at_floor(raw_open)


def _flags(raw_open: Decimal, raw_close: Decimal, band: Band | None) -> frozenset[str]:
    """Flag a fill within two ticks of an edge, and a day that closes at one (rule 4)."""
    if band is None:
        return frozenset()

    flags = set()

    if band.near(raw_open):
        flags.add("near_band")

    if band.at_ceiling(raw_close) or band.at_floor(raw_close):
        flags.add("closed_at_limit")

    return frozenset(flags)


def _whole(quantity: Decimal) -> Decimal:
    """Floor to whole shares."""
    return quantity.to_integral_value(ROUND_FLOOR)


def _floor(quantity: Decimal, lot: Decimal) -> Decimal:
    return (quantity / lot).to_integral_value(ROUND_FLOOR) * lot


def _shares_due(book: _Book, name: str, raw: Decimal, factor: Decimal, i: int) -> int:
    """The first session index at which ``raw`` shares of ``name`` at ``factor`` are sellable."""
    total = Decimal(0)

    for lot in sorted(book.holdings.get(name, ()), key=lambda batch: batch.usable):
        total += lot.raw_at(factor)

        if total >= raw:
            return max(lot.usable, i)

    return i


def _cash_due(book: _Book, cost: Decimal, i: int) -> int | None:
    """The first session index at which settled plus released cash covers ``cost``."""
    for usable in sorted({usable for _, usable in book.pending}):
        if book.usable_cash(usable) >= cost:
            return max(usable, i)

    return None


def _periods(
    opens: Sequence[tuple[date, Decimal]], sessions: Sequence[date], equity: Mapping[date, Decimal]
) -> list[PeriodReturn]:
    """Return per-period returns, from one fill's open to the next; the last to the final close.

    Each fill's equity is taken before it trades, so a period carries its own
    entry costs. With no friction this is the open-to-open twin of the labels.
    """
    returns = [
        PeriodReturn(start, end, float(after / before - 1))
        for (start, before), (end, after) in itertools.pairwise(opens)
    ]

    if opens:
        start, before = opens[-1]
        returns.append(PeriodReturn(start, sessions[-1], float(equity[sessions[-1]] / before - 1)))

    return returns


def _parameters(
    targets: Mapping[date, Mapping[str, float]] | Weigh,
    config: BacktestConfig,
    settle_days: int,
    rebalances: Sequence[date] | None,
    lookback: Lookback | None,
    strategy: str | None,
    constructor: str | None,
) -> dict[str, object]:
    """Every input that changes the result, so a changed one is a new trial (rule 10)."""
    costs = config.costs
    parameters: dict[str, object] = {
        "strategy": strategy or getattr(targets, "__qualname__", "fixed_targets"),
        "constructor": constructor,
        "costs": {
            "buy_fee": costs.buy_fee,
            "sell_fee": costs.sell_fee,
            "sell_tax": costs.sell_tax,
            "spread": costs.spread,
            "slippage": costs.slippage,
        },
        "participation": config.participation,
        "initial_capital": str(config.initial_capital),
        "lot": config.lot,
        "settle_days": settle_days,
    }

    if callable(targets):
        parameters["rebalances"] = [t.isoformat() for t in rebalances or ()]
        parameters["lookback"] = None if lookback is None else lookback.sessions
    else:
        rendered = {t.isoformat(): dict(sorted(w.items())) for t, w in sorted(targets.items())}
        canonical = json.dumps(rendered, sort_keys=True, separators=(",", ":"))
        parameters["targets_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    return parameters
