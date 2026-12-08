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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Literal

from personal_quant.analytics.calibration import CostModel
from personal_quant.research.experiments import RunRecord
from personal_quant.research.history import PointInTimeHistory
from personal_quant.research.protocols import Bar, Dataset, Lookback, PeriodReturn

__all__ = [
    "EXPERIMENT",
    "STRATEGY",
    "BacktestConfig",
    "BacktestResult",
    "Trade",
    "run_backtest",
]

STRATEGY = "backtest"
"""The U9 strategy every backtest run records (ADR-039 rule 10)."""

EXPERIMENT = "backtest"
"""The one experiment all backtests are trials of (ADR-039 rule 10).

Rule 10's "its own experiment" is one experiment for backtests, apart from the
factor evaluations: a changed strategy, cost or cap is a new trial of it, told
apart by its ``params`` hash, so ``trial_count`` counts every configuration tried.
"""

_VENUE = "HOSE"
_LIMIT = Decimal("0.07")  # HOSE's band (PriceLimit, Domain/Exchanges)
_TICKS = (
    (Decimal(0), Decimal(10)),
    (Decimal(10_000), Decimal(50)),
    (Decimal(50_000), Decimal(100)),
)
_TOLERANCE = 1e-9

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

    Quantities are raw shares at the fill bar and ``price`` the raw fill price.
    ``reason`` is the last constraint that cut the order, or ``None`` when it
    filled in full. A deferred order is logged at each session it could not fill.
    """

    session: date
    instrument_id: str
    side: Side
    target_quantity: Decimal
    filled_quantity: Decimal
    price: Decimal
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
    side: Side
    instrument_id: str
    target: Decimal  # raw shares, before any constraint
    quantity: Decimal  # raw shares, after the lot and the cap
    reason: Reason | None
    due: int  # session index from which T+2 lets it fill
    lot: Decimal  # the lot a cash cut re-floors to


@dataclass(slots=True)
class _Book:
    """Cash and holdings, with what T+2 has not yet released."""

    settled: Decimal
    pending: list[tuple[Decimal, int]] = field(default_factory=list)  # (cash, usable from)
    holdings: dict[str, list[tuple[Decimal, int]]] = field(default_factory=dict)  # adjusted, from

    def release(self, index: int) -> None:
        self.settled += sum((cash for cash, usable in self.pending if usable <= index), Decimal(0))
        self.pending = [(cash, usable) for cash, usable in self.pending if usable > index]

    def cash(self) -> Decimal:
        return self.settled + sum((cash for cash, _ in self.pending), Decimal(0))

    def held(self, name: str, index: int | None = None) -> Decimal:
        return sum(
            (q for q, usable in self.holdings.get(name, ()) if index is None or usable <= index),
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

    def take(self, name: str, adjusted: Decimal) -> None:
        # Settled shares only, oldest first; the caller has checked they suffice.
        left = adjusted
        kept: list[tuple[Decimal, int]] = []

        for q, usable in sorted(self.holdings.get(name, ()), key=lambda batch: batch[1]):
            used = min(q, left)
            left -= used

            if q - used > 0:
                kept.append((q - used, usable))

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
    experiment: str = EXPERIMENT,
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
        experiment: The U9 experiment; one for all backtests by default.

    Returns:
        The trade log, the equity curve, the per-period returns and the run.

    Raises:
        ValueError: A cost figure is ``None``, a rebalance is not a session, a
            weight is negative, weights sum above 1, or a name is not a HOSE
            member at its rebalance.
        LookAheadError: A weight function read a bar after its rebalance.
    """
    started = datetime.now(UTC)
    buy_rate, sell_rate = _legs(config.costs)
    sessions = list(dataset.sessions)
    index_of = {session: index for index, session in enumerate(sessions)}
    venues = {i.instrument_id: i.exchange for i in dataset.manifest.instruments}
    plan = _plan(dataset, targets, rebalances, lookback, index_of, venues)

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
        _exits(dataset, sessions, i, leaving, book, trades, config, sell_rate, settle_days)

        pending = _fill(
            dataset, sessions, i, pending, book, trades, buy_rate, sell_rate, settle_days
        )

        for name in list(book.holdings):
            bar = dataset.bars_of(name).get(session)

            if bar is not None:
                marks[name] = bar.close

        equity[session] = book.cash() + sum(
            (book.held(name) * marks.get(name, Decimal(0)) for name in book.holdings), Decimal(0)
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

    return BacktestResult(trades, equity, period_returns, book.cash(), run)


def _legs(costs: CostModel) -> tuple[Decimal, Decimal]:
    """Split ADR-037's costs per leg (rule 5); refuse a missing figure rather than default it."""
    for name in ("buy_fee", "sell_fee", "sell_tax", "spread", "slippage"):
        if getattr(costs, name) is None:
            raise ValueError(f"A backtest needs every cost figure; {name} is None.")

    def d(value: float | None) -> Decimal:
        return Decimal(str(value))

    half = d(costs.spread) / 2
    return (
        d(costs.buy_fee) + half + d(costs.slippage),
        d(costs.sell_fee) + d(costs.sell_tax) + half + d(costs.slippage),
    )


def _plan(
    dataset: Dataset,
    targets: Mapping[date, Mapping[str, float]] | Weigh,
    rebalances: Sequence[date] | None,
    lookback: Lookback | None,
    index_of: Mapping[date, int],
    venues: Mapping[str, str],
) -> dict[int, Mapping[str, float]]:
    """Resolve the targets by rebalance session index, checked (rules 1, 3 and 9)."""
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
            raise ValueError(f"Weights at {t} must be non-negative and sum to at most 1.")

        members = dataset.members_on(t)

        for name, weight in weights.items():
            if weight > 0 and name not in members:
                raise ValueError(f"{name} is not a universe member at {t}.")

            if weight > 0 and venues.get(name) != _VENUE:
                raise ValueError(f"{name} is not a {_VENUE} name; v1 trades {_VENUE} only.")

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
        total += book.held(name) * (price or Decimal(0))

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
    """Turn target weights into orders at fill session i, lotted and capped.

    Capital is the equity at the fill bar's open, the price the order is sized
    at, so a rebalance to unchanged weights trades nothing.
    """
    session, signal = sessions[i], sessions[i - 1]
    lot = Decimal(config.lot)
    orders: list[_Order] = []

    for name in sorted(set(weights) | set(book.holdings)):
        bar = dataset.bars_of(name).get(session)

        if bar is None:
            continue

        raw_open = bar.open / bar.price_factor
        held = book.held(name) * bar.price_factor
        wanted = (Decimal(str(weights.get(name, 0.0))) * capital / raw_open).to_integral_value(
            ROUND_FLOOR
        )
        side: Side = "buy" if wanted > held else "sell"
        target = wanted - held if side == "buy" else held - wanted

        if target <= 0:
            continue

        # Selling out entirely is not lotted: the whole position goes.
        quantity = target if side == "sell" and wanted == 0 else _floor(target, lot)
        reason: Reason | None = "lot" if quantity < target else None

        signal_bar = dataset.bars_of(name).get(signal)
        volume = Decimal(signal_bar.volume if signal_bar else 0)
        cap = _floor(Decimal(str(config.participation)) * volume * bar.price_factor, lot)

        if quantity > cap:
            quantity, reason = cap, "cap"

        orders.append(_Order(side, name, target, quantity, reason, i, lot))

    return orders


def _fill(
    dataset: Dataset,
    sessions: Sequence[date],
    i: int,
    orders: list[_Order],
    book: _Book,
    trades: list[Trade],
    buy_rate: Decimal,
    sell_rate: Decimal,
    settle_days: int,
) -> list[_Order]:
    """Fill what can fill at session i's open, sells first; return the deferred orders."""
    session = sessions[i]
    deferred: list[_Order] = []

    for order in sorted(orders, key=lambda o: o.side != "sell"):
        bar = dataset.bars_of(order.instrument_id).get(session)

        if bar is None:
            continue

        raw_open = bar.open / bar.price_factor

        if order.due > i:
            _log(trades, session, order, raw_open, Decimal(0), "t2_deferral")
            deferred.append(order)
            continue

        band = _band(dataset, sessions, i, bar)

        if band is not None and _locked(order.side, raw_open, band):
            _log(trades, session, order, raw_open, Decimal(0), "lock")
            continue

        flags = _flags(raw_open, bar.close / bar.price_factor, band)
        quantity, reason = order.quantity, order.reason

        if order.side == "sell":
            sellable = book.held(order.instrument_id, i) * bar.price_factor

            if sellable < quantity:
                # T+2: wait for the shares this sale needs (rule 2).
                order.due = _shares_due(book, order.instrument_id, quantity / bar.price_factor, i)
                _log(trades, session, order, raw_open, Decimal(0), "t2_deferral")
                deferred.append(order)
                continue

            book.take(order.instrument_id, quantity / bar.price_factor)
            book.credit(quantity * raw_open * (1 - sell_rate), i + settle_days, i)
            _log(trades, session, order, raw_open, quantity, reason, flags)
            continue

        cost = quantity * raw_open * (1 + buy_rate)

        if cost > book.settled:
            due = _cash_due(book, cost, i)

            if due is not None and due > i:
                # The buy needs unsettled sale cash: deferred, same quantity (rule 2).
                order.due = due
                _log(trades, session, order, raw_open, Decimal(0), "t2_deferral")
                deferred.append(order)
                continue

            affordable = _floor(book.settled / (raw_open * (1 + buy_rate)), order.lot)
            quantity, reason = min(quantity, affordable), "cash"
            cost = quantity * raw_open * (1 + buy_rate)

        if quantity > 0:
            book.settled -= cost
            book.holdings.setdefault(order.instrument_id, []).append(
                (quantity / bar.price_factor, i + settle_days)
            )

        _log(
            trades,
            session,
            order,
            raw_open,
            quantity,
            reason,
            flags if quantity > 0 else frozenset(),
        )

    return deferred


def _log(
    trades: list[Trade],
    session: date,
    order: _Order,
    price: Decimal,
    filled: Decimal,
    reason: Reason | None,
    flags: frozenset[str] = frozenset(),
) -> None:
    trades.append(
        Trade(session, order.instrument_id, order.side, order.target, filled, price, reason, flags)
    )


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
    sell_rate: Decimal,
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
        held = book.held(name) * bar.price_factor

        if _announced(dataset, name, session):
            band = _band(dataset, sessions, i, bar)
            signal_bar = dataset.bars_of(name).get(sessions[i - 1]) if i > 0 else None
            volume = Decimal(signal_bar.volume if signal_bar else 0)
            cap = _floor(
                Decimal(str(config.participation)) * volume * bar.price_factor, Decimal(config.lot)
            )

            if band is not None and _locked("sell", raw_open, band):
                trades.append(Trade(session, name, "sell", held, Decimal(0), raw_open, "lock"))
            else:
                quantity = min(held, cap)
                reason: Reason | None = "cap" if quantity < held else None

                if quantity > 0:
                    book.take(name, quantity / bar.price_factor)
                    book.credit(quantity * raw_open * (1 - sell_rate), i + settle_days, i)
                    trades.append(
                        Trade(
                            session,
                            name,
                            "sell",
                            held,
                            quantity,
                            raw_open,
                            reason,
                            _flags(raw_open, raw_close, band),
                        )
                    )

        rest = book.held(name) * bar.price_factor

        if rest > 0:
            book.holdings.pop(name)
            book.credit(rest * raw_close * (1 - sell_rate), i + settle_days, i)
            trades.append(
                Trade(session, name, "sell", rest, rest, raw_close, None, frozenset({"close_fill"}))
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


def _band(
    dataset: Dataset, sessions: Sequence[date], i: int, bar: Bar
) -> tuple[Decimal, Decimal] | None:
    """The raw (floor, ceiling) of session i, or ``None`` with no previous close.

    The reference is the previous close restated in today's raw terms (the
    adjusted close over today's factor), rounded to the tick: on an ex-date
    that is the entitlement-restated reference, otherwise the raw close itself.
    """
    previous = dataset.bars_of(bar.instrument_id).get(sessions[i - 1]) if i > 0 else None

    if previous is None:
        return None

    reference = _round_to_tick(previous.close / bar.price_factor)
    ceiling = reference * (1 + _LIMIT)
    floor = reference * (1 - _LIMIT)
    return (
        _to_tick(floor, ROUND_CEILING),
        _to_tick(ceiling, ROUND_FLOOR),
    )


def _locked(side: Side, raw_open: Decimal, band: tuple[Decimal, Decimal]) -> bool:
    """A buy at the ceiling or a sell at the floor, "at" meaning within one tick (rule 4)."""
    floor, ceiling = band
    return (
        raw_open >= ceiling - _tick(ceiling) if side == "buy" else raw_open <= floor + _tick(floor)
    )


def _flags(
    raw_open: Decimal, raw_close: Decimal, band: tuple[Decimal, Decimal] | None
) -> frozenset[str]:
    """Flag a fill within two ticks of an edge, and a day that closes at one (rule 4)."""
    if band is None:
        return frozenset()

    floor, ceiling = band
    flags = set()

    if raw_open >= ceiling - 2 * _tick(ceiling) or raw_open <= floor + 2 * _tick(floor):
        flags.add("near_band")

    if raw_close >= ceiling - _tick(ceiling) or raw_close <= floor + _tick(floor):
        flags.add("closed_at_limit")

    return frozenset(flags)


def _tick(price: Decimal) -> Decimal:
    """HOSE's tick for a price (TickSchedule, Domain/Exchanges)."""
    return next(tick for start, tick in reversed(_TICKS) if price >= start)


def _round_to_tick(price: Decimal) -> Decimal:
    """Nearest tick, an exact half rounding up, as TickSchedule.RoundToTick does."""
    tick = _tick(price)
    return (price / tick).to_integral_value(ROUND_HALF_UP) * tick


def _to_tick(price: Decimal, rounding: str) -> Decimal:
    """A band edge onto a quotable price: the ceiling down, the floor up."""
    tick = _tick(price)
    return (price / tick).to_integral_value(rounding) * tick


def _floor(quantity: Decimal, lot: Decimal) -> Decimal:
    return (quantity / lot).to_integral_value(ROUND_FLOOR) * lot


def _shares_due(book: _Book, name: str, adjusted: Decimal, i: int) -> int:
    """The first session index at which ``adjusted`` shares of ``name`` are sellable."""
    total = Decimal(0)

    for q, usable in sorted(book.holdings.get(name, ()), key=lambda batch: batch[1]):
        total += q

        if total >= adjusted:
            return max(usable, i)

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
