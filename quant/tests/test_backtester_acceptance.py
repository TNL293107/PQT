"""Sprint 12 acceptance for the backtester (ADR-039), written by QA + QC before the code.

Every test here runs against the engine. A rule decided before its code (today:
REVISION 3) gets its test first, marked ``xfail(strict=True)`` with the
failure expected and the reason, until the rule lands and Dev removes it.
Every number is invented (ADR-041); none is a real price.

The interface, in ``personal_quant.backtesting.engine``. Change the names only
by agreement with QA + QC, so these stay the oracle:

* ``BacktestConfig(costs: CostModel, participation: float, initial_capital:
  Decimal, lot: int = 100)``. ``participation`` is a fraction of the signal
  session's volume (ADR-039 rule 6); ``lot`` 1 turns lots off for the
  reconciliation. Units (ADR-039 rule 7, Moderator option (a)):
  - Orders are sized and lotted in RAW shares at the fill bar, the shares the
    exchange trades: ``floor(weight x equity / raw open)``, then lots. The
    equity is valued at the fill bar's open (Lead, 2026-12-08), the same open
    the market-on-open order fills at, not at the close of t.
  - The rule 6 cap is counted in adjusted shares (t's volume), converted to
    raw at the fill bar's ``price_factor``, then lotted.
  - The ledger, cash and marks are ADJUSTED. Raw price = adjusted /
    ``price_factor`` and raw shares = adjusted x ``price_factor``, so cash
    moves raw qty x raw price = adjusted qty x adjusted price.
  ``run_backtest`` raises ``ValueError`` for a dataset with any name off HOSE
  (rule 3), and for a negative weight or weights summing above 1 (rule 9).
* ``run_backtest(dataset, targets, config, *, settle_days=3, rebalances=None,
  lookback=None, constructor=None) -> BacktestResult``.
  ``settle_days`` is how many sessions after a fill its shares and cash are
  usable (3: the open of f+3, ADR-039 rule 2); the reconciliation passes 0.
  ``constructor`` names the ``PortfolioConstructor`` in the run's parameters
  and in its experiment, ``backtest/{dataset_id}/{constructor}`` in lower
  snake_case (rule 10, Lead decision C as REVISION 3 restates it). Fixed
  weight targets are named ``fixed_targets``; a weight function without a
  ``constructor`` is refused.
  ``targets``
  maps each rebalance session t to target weights ``{instrument: weight}``
  (non-negative, summing to at most 1, rule 9). The weights are the
  ``PortfolioConstructor``'s output. ``targets`` may instead be a callable
  ``weigh(history: PointInTimeHistory) -> {instrument: weight}``, called at
  each session of the keyword ``rebalances`` with a history cut at that
  session and the keyword ``lookback`` (rule 1: a read after t raises
  ``LookAheadError``).
* ``BacktestResult``: ``trades`` (``list[Trade]``), ``equity``
  (``dict[date, Decimal]``, marked at each close), ``period_returns``
  (``list[PeriodReturn]``, rebalance to rebalance), ``cash`` (final, VND),
  ``run`` (the ``RunRecord`` of rule 10, ``research.experiments``).
* ``Trade``: ``session``, ``instrument_id``, ``side`` (``"buy"``/``"sell"``),
  ``target_quantity`` and ``filled_quantity`` (RAW shares at the fill bar),
  ``price`` (the RAW price: the open, rule 8's last member close for a
  ``"close_fill"``, or the open an unfilled order was judged at),
  ``adjusted_quantity`` (``filled_quantity`` / ``price_factor``) and
  ``adjusted_price`` (``price`` x ``price_factor``), the same fill on the
  adjusted series the ledger keeps, for audit: their product equals
  ``filled_quantity x price``,
  ``reason`` (why filled differs from target: ``"lot"``, ``"cap"``, ``"lock"``,
  ``"t2_deferral"``, ``"cash"``, or ``None``; a deferred order is logged at
  each session it could not fill, with ``filled_quantity`` 0), ``flags`` (a set: ``"near_band"``
  for a fill within two ticks of a band edge, ``"closed_at_limit"`` for a fill
  on a day that closes at the limit, ``"close_fill"`` for rule 8's exception).

Helpers here build tiny datasets with ``synthetic.py``: one or two HOSE names,
raw and adjusted prices equal (``price_factor`` 1) unless a test needs them to
differ, volume large enough that the cap never binds unless tested.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from personal_quant.analytics.calibration import CostModel
from personal_quant.research.datasets import CanonicalDataset, LocalDatasetProvider
from personal_quant.research.experiments import parameters_hash
from personal_quant.research.history import LookAheadError, PointInTimeHistory
from personal_quant.research.protocols import Lookback
from synthetic import SyntheticBar, SyntheticDataset, weekdays, write_dataset

SESSIONS = weekdays(date(2027, 1, 4), 12)
DATASET = "b0a1c2d3e4f50617"
BIG = 10_000_000  # volume: the cap never binds unless a test lowers it

# The engine is imported by name and its result typed Any, so the asserts below
# stay the contract rather than the engine's own annotations.
Result = Any

FREE = CostModel(buy_fee=0.0, sell_fee=0.0, sell_tax=0.0, spread=0.0, slippage=0.0)
COSTS = CostModel(buy_fee=0.0015, sell_fee=0.0015, sell_tax=0.001, spread=0.002, slippage=0.0005)


def _revision_3(raises: type[BaseException]) -> pytest.MarkDecorator:
    # A REVISION 3 rule Dev has not built yet. Strict, and tied to the failure
    # expected today, so any other error is red and a pass turns it red too.
    return pytest.mark.xfail(strict=True, raises=raises, reason="REVISION 3, Dev")


def _engine() -> Any:  # noqa: ANN401 - the module is not built yet
    # By name, so mypy passes before Dev's engine lands; ImportError until then.
    return importlib.import_module("personal_quant.backtesting.engine")


def _flat(name: str, price: str, volume: int = BIG) -> list[SyntheticBar]:
    return [SyntheticBar(name, s, Decimal(price), volume=volume) for s in SESSIONS]


def _write(
    tmp_path: Path, bars: list[SyntheticBar], names: tuple[str, ...] = ("aaa",)
) -> CanonicalDataset:
    write_dataset(
        tmp_path,
        SyntheticDataset(
            dataset_id=DATASET,
            bars=bars,
            spells={n: [(SESSIONS[0], None)] for n in names},
        ),
    )
    return LocalDatasetProvider(tmp_path).open(DATASET)


def _run(
    dataset: CanonicalDataset,
    targets: Mapping[date, Mapping[str, float]],
    costs: CostModel = FREE,
    capital: str = "10000000",
    participation: float = 1.0,
) -> Result:
    e = _engine()
    config = e.BacktestConfig(
        costs=costs, participation=participation, initial_capital=Decimal(capital)
    )
    return e.run_backtest(dataset, targets, config)


def _fills(result: Result, side: str) -> list[Any]:
    return [t for t in result.trades if t.side == side]


# --- Lot (rule 3) -------------------------------------------------------------


def test_an_order_for_250_shares_fills_200_and_the_rest_stays_cash(tmp_path: Path) -> None:
    # Price 10,000 and capital 2,500,000: the target is 250 shares; lots of 100
    # floor it to 200, so 2,000,000 is spent and 500,000 stays cash.
    dataset = _write(tmp_path, _flat("aaa", "10000"))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}}, capital="2500000")

    buy = _fills(result, "buy")[0]
    assert (buy.target_quantity, buy.filled_quantity, buy.reason) == (250, 200, "lot")
    assert result.cash == Decimal("500000")


def test_a_buy_the_cash_cannot_cover_after_costs_is_cut_for_cash(tmp_path: Path) -> None:
    # Capital 1,000,000 at 10,000: the target is 100 shares. The buy leg costs
    # 0.0015 + 0.002/2 + 0.0005 = 0.3%, so 100 shares need 1,003,000: no lot is
    # affordable, nothing fills, and the reason is "cash", not "lot".
    dataset = _write(tmp_path, _flat("aaa", "10000"))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}}, costs=COSTS, capital="1000000")

    buy = _fills(result, "buy")[0]
    assert (buy.target_quantity, buy.filled_quantity, buy.reason) == (100, 0, "cash")
    assert result.cash == Decimal("1000000")


# --- T+2 (rule 2): usable from the open of f+3 ---------------------------------


def test_shares_bought_at_f_are_not_sold_before_the_open_of_f_plus_3(tmp_path: Path) -> None:
    # Buy fills at the open of session 1 (f = 1). Exiting at rebalance 1 would
    # sell at session 2 (f+1) and rebalance 2 at session 3 (f+2): both blocked.
    # The first sale fills at session 4, the open of f+3.
    dataset = _write(tmp_path, _flat("aaa", "10000"))
    targets = {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[1]: {}, SESSIONS[2]: {}, SESSIONS[3]: {}}

    result = _run(dataset, targets)

    assert _fills(result, "buy")[0].session == SESSIONS[1]
    sold = [t for t in _fills(result, "sell") if t.filled_quantity > 0]
    assert sold[0].session == SESSIONS[4]


def test_sale_cash_from_f_is_not_spent_before_the_open_of_f_plus_3(tmp_path: Path) -> None:
    # aaa is held, sold at the open of session 4 (f = 4). At rebalance 4 the
    # strategy wants bbb with that cash: the buy is deferred to the open of
    # session 7 (f+3) and marked t2_deferral, not filled at session 5 or 6.
    dataset = _write(tmp_path, _flat("aaa", "10000") + _flat("bbb", "10000"), ("aaa", "bbb"))
    targets = {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {"bbb": 1.0}}

    result = _run(dataset, targets)

    bbb = [t for t in _fills(result, "buy") if t.instrument_id == "bbb"]
    deferred = [t for t in bbb if t.filled_quantity == 0]
    filled = [t for t in bbb if t.filled_quantity > 0]
    assert deferred
    assert {t.reason for t in deferred} == {"t2_deferral"}
    assert all(t.session < SESSIONS[7] for t in deferred)
    assert filled[0].session == SESSIONS[7]


def test_a_buy_needing_unsettled_cash_is_deferred_and_rechecked_at_f_plus_3(tmp_path: Path) -> None:
    # As above, but bbb's open at session 7 is at its ceiling (rule 4): the
    # deferred buy is re-checked against that bar and does not fill.
    bars = _flat("aaa", "10000") + [
        SyntheticBar(
            "bbb", s, Decimal("10000"), volume=BIG, open=Decimal("10700") if i == 7 else None
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars, ("aaa", "bbb"))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {"bbb": 1.0}})

    at7 = [t for t in result.trades if t.instrument_id == "bbb" and t.session == SESSIONS[7]]
    assert at7
    assert (at7[0].filled_quantity, at7[0].reason) == (0, "lock")


# --- Bands and locked limits (rule 4), on raw prices ---------------------------


def test_a_buy_does_not_fill_when_the_open_is_at_the_ceiling(tmp_path: Path) -> None:
    # Reference (session 0's close) 20,000; HOSE band 7%: ceiling 21,400. Session
    # 1 opens at 21,400, at the ceiling: no buy. (Tick at 20,000+ is 50.)
    bars = [
        SyntheticBar(
            "aaa", s, Decimal("20000"), volume=BIG, open=Decimal("21400") if i == 1 else None
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}})

    first = _fills(result, "buy")[0]
    assert (first.session, first.filled_quantity, first.reason) == (SESSIONS[1], 0, "lock")


def test_a_sell_does_not_fill_when_the_open_is_at_the_floor(tmp_path: Path) -> None:
    # Held from session 1; exit ordered at rebalance 3, so the sale is due at
    # the open of session 4 (the open of f+3). Floor of 20,000 x 0.93 = 18,600.
    bars = [
        SyntheticBar(
            "aaa", s, Decimal("20000"), volume=BIG, open=Decimal("18600") if i == 4 else None
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {}})

    at4 = [t for t in _fills(result, "sell") if t.session == SESSIONS[4]]
    assert at4
    assert (at4[0].filled_quantity, at4[0].reason) == (0, "lock")


def test_the_lock_is_judged_on_raw_prices_not_adjusted_ones(tmp_path: Path) -> None:
    # price_factor 0.4: adjusted = raw x 0.4. Raw: reference 20,000, ceiling
    # 21,400, open 21,350 = one tick (50, the HOSE tick at 10,000+) under the
    # ceiling, so "at" the band: no buy. Judged on adjusted prices instead:
    # reference 8,000, ceiling 8,560, open 8,540 = 20 under, and below 10,000
    # the HOSE tick is 10, so two ticks under: it would fill. Raw decides.
    factor = Decimal("0.4")
    bars = [
        SyntheticBar(
            "aaa",
            s,
            Decimal("20000") * factor,
            volume=BIG,
            open=(Decimal("21350") * factor) if i == 1 else None,
            price_factor=factor,
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}})

    first = _fills(result, "buy")[0]
    assert (first.filled_quantity, first.reason) == (0, "lock")
    assert first.price == Decimal("21350")  # the trade log is in RAW terms (REVISION 2)


# --- Costs (rule 5) -----------------------------------------------------------


def test_one_round_trip_by_hand(tmp_path: Path) -> None:
    # Capital 10,000,000, weight 0.41: 4,100,000 / 20,000 = 205, floored to the
    # lot of 200. Buy at 20,000, sell at 22,000.
    #   buy notional 4,000,000 x (0.0015 + 0.002/2 + 0.0005) = 12,000
    #   sell notional 4,400,000 x (0.0015 + 0.001 + 0.002/2 + 0.0005) = 17,600
    #   final cash = 10,000,000 - 4,012,000 + 4,400,000 - 17,600 = 10,370,400
    bars = [
        SyntheticBar("aaa", s, Decimal("20000") if i < 4 else Decimal("22000"), volume=BIG)
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.41}, SESSIONS[3]: {}}, costs=COSTS)

    assert _fills(result, "buy")[0].filled_quantity == 200
    assert result.cash == Decimal("10370400")


def test_the_sell_tax_is_charged_on_sells_only(tmp_path: Path) -> None:
    # Only the sell tax is non-zero. Weight 0.41 buys 200 at 20,000 (4,000,000)
    # for nothing; selling them at 20,000 costs 0.001 x 4,000,000 = 4,000.
    tax_only = CostModel(buy_fee=0.0, sell_fee=0.0, sell_tax=0.001, spread=0.0, slippage=0.0)
    dataset = _write(tmp_path, _flat("aaa", "20000"))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.41}, SESSIONS[3]: {}}, costs=tax_only)

    assert result.cash == Decimal("10000000") - Decimal("4000")


def test_a_cost_figure_of_none_is_refused(tmp_path: Path) -> None:
    dataset = _write(tmp_path, _flat("aaa", "20000"))
    missing = CostModel(buy_fee=0.0015, sell_fee=0.0015, sell_tax=None, spread=0.0, slippage=0.0)

    with pytest.raises(ValueError, match="sell_tax"):
        _run(dataset, {SESSIONS[0]: {"aaa": 1.0}}, costs=missing)


# --- Participation (rule 6) ---------------------------------------------------


def test_an_order_above_the_cap_fills_only_the_cap_and_the_rest_is_dropped(tmp_path: Path) -> None:
    # Signal session 0's volume is 1,000; participation 0.1 caps the order at
    # 100 shares although the target is 500. The 400 are dropped, not carried.
    bars = [SyntheticBar("aaa", s, Decimal("10000"), volume=1_000) for s in SESSIONS]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}}, participation=0.1)

    buys = _fills(result, "buy")
    assert (buys[0].target_quantity, buys[0].filled_quantity, buys[0].reason) == (500, 100, "cap")
    assert sum(t.filled_quantity for t in buys) == 100


def test_the_cap_reads_the_signal_sessions_volume_not_the_fill_bar(tmp_path: Path) -> None:
    # Session 0 (signal) trades 1,000; session 1 (fill) trades 1,000,000. The cap
    # is 10% of 1,000 = 100, never 10% of the fill bar.
    bars = [
        SyntheticBar("aaa", s, Decimal("10000"), volume=1_000 if i == 0 else 1_000_000)
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}}, participation=0.1)

    assert _fills(result, "buy")[0].filled_quantity == 100


# --- Corporate action (rule 7) -------------------------------------------------


def test_holding_through_an_invented_bonus_changes_equity_only_by_the_market(
    tmp_path: Path,
) -> None:
    # An invented 2-for-1 bonus at session 6: the adjusted series halves the
    # factor before it and is flat at 10,000 adjusted throughout, so no market
    # move. Equity marked on the adjusted series must not change at the
    # ex-date, and no dividend is credited.
    bars = [
        SyntheticBar(
            "aaa",
            s,
            Decimal("10000"),
            volume=BIG,
            price_factor=Decimal("0.5") if i < 6 else Decimal("1"),
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}})

    assert result.equity[SESSIONS[5]] == result.equity[SESSIONS[6]]


def test_a_cash_dividend_is_not_credited_on_top_of_the_adjusted_series(
    tmp_path: Path,
) -> None:
    # An invented cash dividend of 500 on a raw 10,000 at session 6: the raw
    # price drops to 9,500 and the factor before the ex-date is 0.95, so the
    # adjusted series is flat at 9,500. The adjusted series already carries the
    # dividend; crediting it as cash too would lift equity at the ex-date.
    bars = [
        SyntheticBar(
            "aaa",
            s,
            Decimal("9500"),
            volume=BIG,
            price_factor=Decimal("0.95") if i < 6 else Decimal("1"),
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}})

    assert result.equity[SESSIONS[5]] == result.equity[SESSIONS[6]]


# --- Universe exit (rule 8) ----------------------------------------------------


# ADR-039 rule 8 (PR #42): a point-in-time dataset holds no bar after a name's
# last member session, so the exit trades inside the spell. An announced leaver
# is sold at the OPEN of its last member session; it closes at that session's
# CLOSE, net and flagged "close_fill", when the removal was not announced in
# time, the open is locked, or the cap leaves a remainder.


def _leaver(
    tmp_path: Path,
    last_open: str | None = None,
    announced: date | None = SESSIONS[5],
    signal_volume: int = BIG,
) -> CanonicalDataset:
    # aaa is a member for sessions 0..7 (spell ends at 8, so 7 is its last
    # member session) and has bars only there; bbb stays, so the dataset spans.
    # Session 6 is the exit sale's signal session (rule 6 reads its volume).
    bars = [
        SyntheticBar(
            "aaa",
            s,
            Decimal("20000"),
            volume=signal_volume if i == 6 else BIG,
            open=Decimal(last_open) if (last_open and i == 7) else None,
        )
        for i, s in enumerate(SESSIONS[:8])
    ] + _flat("bbb", "10000")
    write_dataset(
        tmp_path,
        SyntheticDataset(
            dataset_id=DATASET,
            bars=bars,
            spells={
                "aaa": [(SESSIONS[0], SESSIONS[8], announced)],
                "bbb": [(SESSIONS[0], None)],
            },
        ),
    )
    return LocalDatasetProvider(tmp_path).open(DATASET)


def test_an_announced_leaver_is_sold_at_the_open_of_its_last_member_session(
    tmp_path: Path,
) -> None:
    # Held from session 1 (200 shares), removal announced at session 5. Its last
    # member session is 7: all 200 are sold at session 7's open, not held past.
    result = _run(_leaver(tmp_path), {SESSIONS[0]: {"aaa": 0.5}})

    sold = [t for t in _fills(result, "sell") if t.filled_quantity > 0]
    assert [(t.session, t.filled_quantity) for t in sold] == [(SESSIONS[7], 200)]
    assert "close_fill" not in sold[0].flags


def test_an_exit_locked_at_its_last_open_closes_at_the_last_member_close(
    tmp_path: Path,
) -> None:
    # Session 7 opens at the floor (20,000 x 0.93 = 18,600): the open sale is
    # blocked (rule 4), so the position closes at session 7's close, 20,000,
    # net of sell costs, flagged "close_fill".
    result = _run(_leaver(tmp_path, last_open="18600"), {SESSIONS[0]: {"aaa": 0.5}})

    sells = _fills(result, "sell")
    blocked = [t for t in sells if t.session == SESSIONS[7] and t.filled_quantity == 0]
    closed = [t for t in sells if "close_fill" in t.flags]
    assert blocked
    assert blocked[0].reason == "lock"
    assert [(t.session, t.filled_quantity, t.price) for t in closed] == [
        (SESSIONS[7], 200, Decimal("20000"))
    ]


@pytest.mark.parametrize("announced", [SESSIONS[7], SESSIONS[8]], ids=["on_last", "after"])
def test_an_exit_not_announced_in_time_closes_at_the_last_member_close(
    tmp_path: Path, announced: date
) -> None:
    # The removal is announced on the last member session (7) or after it (8);
    # rule 8 needs it strictly earlier. Selling at session 7's open (20,500)
    # would use what was not yet known, so all 200 close at session 7's close,
    # 20,000, flagged "close_fill".
    dataset = _leaver(tmp_path, last_open="20500", announced=announced)
    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}})

    sold = [t for t in _fills(result, "sell") if t.filled_quantity > 0]
    assert [(t.session, t.filled_quantity, t.price) for t in sold] == [
        (SESSIONS[7], 200, Decimal("20000"))
    ]
    assert "close_fill" in sold[0].flags


def test_an_exit_the_cap_leaves_short_closes_its_remainder_at_the_last_member_close(
    tmp_path: Path,
) -> None:
    # Session 6's volume is 1,000; participation 0.1 caps the open sale at 100
    # of the 200 held (sessions 0..5 keep the big volume, so the buy fills 200).
    # The other 100 close at session 7's close, 20,000, flagged "close_fill".
    dataset = _leaver(tmp_path, last_open="20500", signal_volume=1_000)
    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}}, participation=0.1)

    sold = [t for t in _fills(result, "sell") if t.filled_quantity > 0]
    at_open = [t for t in sold if "close_fill" not in t.flags]
    at_close = [t for t in sold if "close_fill" in t.flags]
    assert [(t.session, t.filled_quantity, t.price) for t in at_open] == [
        (SESSIONS[7], 100, Decimal("20500"))
    ]
    assert [(t.session, t.filled_quantity, t.price) for t in at_close] == [
        (SESSIONS[7], 100, Decimal("20000"))
    ]


# --- Initial capital (rule 9) --------------------------------------------------


def test_lots_make_the_result_depend_on_initial_capital(tmp_path: Path) -> None:
    # Weight 1.0 at 10,000: capital 1,050,000 buys 100 (105 floors to 100) and
    # 1,990,000 buys 100 too (199 floors to 100), leaving different cash shares.
    dataset = _write(tmp_path, _flat("aaa", "10000"))

    small = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}}, capital="1050000")
    large = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}}, capital="1990000")

    assert _fills(small, "buy")[0].filled_quantity == _fills(large, "buy")[0].filled_quantity == 100
    assert small.cash == Decimal("50000")
    assert large.cash == Decimal("990000")


def test_orders_are_sized_on_the_equity_at_the_fill_bars_open(tmp_path: Path) -> None:
    # Capital 100,000,000. Session 1 buys 5,000 at 10,000 (weight 0.5): cash
    # 50,000,000. Rebalance 4 targets 1.0; session 5 opens at 10,500, inside
    # the 10,700 ceiling over session 4's 10,000 close (four ticks: no flag).
    #   Equity at the fill open: 50,000,000 + 5,000 x 10,500 = 102,500,000;
    #   wanted floor(102,500,000 / 10,500) = 9,761, so the buy targets 4,761,
    #   lotted to 4,700 (49,350,000, within the cash).
    # Mutant (equity at t's close, 100,000,000): wanted 9,523, target 4,523, 4,500.
    bars = [
        SyntheticBar("aaa", s, Decimal("10500") if i >= 5 else Decimal("10000"), volume=BIG)
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(
        dataset, {SESSIONS[0]: {"aaa": 0.5}, SESSIONS[4]: {"aaa": 1.0}}, capital="100000000"
    )

    at5 = [t for t in _fills(result, "buy") if t.session == SESSIONS[5]]
    assert [(t.target_quantity, t.filled_quantity, t.reason) for t in at5] == [(4761, 4700, "lot")]


# --- Near-band and partial-lock flags (rule 4) ---------------------------------


def test_a_day_that_opens_inside_the_band_and_closes_at_the_limit_fills_and_is_flagged(
    tmp_path: Path,
) -> None:
    # Session 1 opens at 20,500 (inside), closes at the 21,400 ceiling: it fills
    # and carries "closed_at_limit".
    bars = [
        SyntheticBar(
            "aaa",
            s,
            Decimal("21400") if i == 1 else Decimal("20000"),
            volume=BIG,
            open=Decimal("20500") if i == 1 else None,
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    buy = _fills(_run(dataset, {SESSIONS[0]: {"aaa": 0.5}}), "buy")[0]

    assert buy.filled_quantity > 0
    assert "closed_at_limit" in buy.flags


def test_a_fill_within_two_ticks_of_a_band_edge_is_flagged(tmp_path: Path) -> None:
    # Ceiling 21,400, tick 50: an open of 21,300 is two ticks under. It is not
    # "at" the band (one tick), so it fills, flagged "near_band".
    bars = [
        SyntheticBar(
            "aaa", s, Decimal("20000"), volume=BIG, open=Decimal("21300") if i == 1 else None
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    buy = _fills(_run(dataset, {SESSIONS[0]: {"aaa": 0.5}}), "buy")[0]

    assert buy.filled_quantity > 0
    assert "near_band" in buy.flags


# --- Look-ahead and recording (rules 1, 10) -------------------------------------


def test_a_target_dated_off_the_dataset_sessions_is_refused(tmp_path: Path) -> None:
    # Input validation, not look-ahead: a rebalance must be one of the
    # dataset's sessions. The look-ahead case is the weight-function test below.
    dataset = _write(tmp_path, _flat("aaa", "10000"))
    with pytest.raises(ValueError, match="not a session"):
        _run(dataset, {date(2099, 1, 1): {"aaa": 1.0}})


def test_a_weight_function_reading_a_later_bar_of_the_dataset_is_refused(
    tmp_path: Path,
) -> None:
    # Session 2's bar exists, but at rebalance session 1 it is the future: a
    # weight function that reads it is refused by the harness (rule 1).
    dataset = _write(tmp_path, _flat("aaa", "10000"))

    def peek(history: PointInTimeHistory) -> Mapping[str, float]:
        history.bar("aaa", SESSIONS[2])
        return {"aaa": 1.0}

    e = _engine()
    config = e.BacktestConfig(costs=FREE, participation=1.0, initial_capital=Decimal("10000000"))

    # The harness's own message: the read session, after the as-of.
    with pytest.raises(
        LookAheadError, match=rf"read {SESSIONS[2]}, after its as-of of {SESSIONS[1]}"
    ):
        e.run_backtest(
            dataset,
            peek,
            config,
            rebalances=[SESSIONS[1]],
            lookback=Lookback(2),
            constructor="peek",  # REVISION 3 refuses a weight function without one
        )


def test_the_run_is_recorded_as_a_backtest_trial_of_its_dataset(tmp_path: Path) -> None:
    # Rule 10: strategy "backtest", the costs, cap and capital in params, the
    # dataset's content hash. A changed cost is a new trial of the same
    # experiment: its params hash differs.
    dataset = _write(tmp_path, _flat("aaa", "10000"))
    targets = {SESSIONS[0]: {"aaa": 0.5}}

    free = _run(dataset, targets).run
    costed = _run(dataset, targets, costs=COSTS).run

    assert free.strategy == "backtest"
    assert free.content_hash == dataset.manifest.content_hash
    assert free.dataset_id == DATASET
    assert {"costs", "participation", "initial_capital"} <= set(free.parameters)
    assert free.experiment == costed.experiment
    assert parameters_hash(free.parameters) != parameters_hash(costed.parameters)


# The Domain's experiment-name rule (Experiment.cs, worker/handlers.py _EXPERIMENT).
_EXPERIMENT_NAME = re.compile(r"^[a-z0-9][a-z0-9_\-./]*\Z")


@_revision_3(raises=AssertionError)
def test_the_experiment_is_named_by_dataset_and_constructor(tmp_path: Path) -> None:
    # (C), REVISION 3: backtest/{dataset_id}/{constructor}, the constructor in
    # lower snake_case; fixed dict targets are "fixed_targets". Every name must
    # pass the Domain's regex, or the worker cannot record the run.
    dataset = _write(tmp_path, _flat("aaa", "10000"))
    e = _engine()
    config = e.BacktestConfig(costs=FREE, participation=1.0, initial_capital=Decimal("10000000"))
    targets = {SESSIONS[0]: {"aaa": 0.5}}

    top = e.run_backtest(dataset, targets, config, constructor="TopQuantile").run
    fixed = e.run_backtest(dataset, targets, config).run

    assert top.experiment == f"backtest/{DATASET}/top_quantile"
    assert fixed.experiment == f"backtest/{DATASET}/fixed_targets"
    assert _EXPERIMENT_NAME.match(top.experiment)
    assert _EXPERIMENT_NAME.match(fixed.experiment)


@_revision_3(raises=pytest.fail.Exception)
def test_a_weight_function_without_a_constructor_is_refused(tmp_path: Path) -> None:
    # REVISION 3: a callable has no name the experiment could use, so a run
    # given one without ``constructor`` is refused rather than filed under a
    # guess. (Today it runs: pytest.raises fails with "DID NOT RAISE".)
    dataset = _write(tmp_path, _flat("aaa", "10000"))
    e = _engine()
    config = e.BacktestConfig(costs=FREE, participation=1.0, initial_capital=Decimal("10000000"))

    def weigh(history: PointInTimeHistory) -> Mapping[str, float]:
        return {"aaa": 0.5}

    with pytest.raises(ValueError, match="constructor"):
        e.run_backtest(dataset, weigh, config, rebalances=[SESSIONS[0]], lookback=Lookback(2))


def test_the_run_reproduces(tmp_path: Path) -> None:
    dataset = _write(tmp_path, _flat("aaa", "10000"))
    targets = {SESSIONS[0]: {"aaa": 0.5}, SESSIONS[4]: {}}

    first = _run(dataset, targets, costs=COSTS)
    second = _run(dataset, targets, costs=COSTS)

    assert first.equity == second.equity
    assert [p.value for p in first.period_returns] == [p.value for p in second.period_returns]


# --- Frictionless open-to-open reconciliation ---------------------------------


def test_frictionless_returns_equal_an_open_to_open_twin(tmp_path: Path) -> None:
    # Costs 0, no lots (lot 1), no cap, no T+2: one name rebalanced every 3
    # sessions, entry at the open after each rebalance. Its per-period return
    # equals the open-to-open return between consecutive entry opens, to 1e-12.
    opens = [
        "10000",
        "10000",
        "10500",
        "10400",
        "10800",
        "11000",
        "10900",
        "11200",
        "11500",
        "11300",
        "11700",
        "12000",
    ]
    bars = [
        SyntheticBar("aaa", s, Decimal(o), volume=BIG, open=Decimal(o))
        for s, o in zip(SESSIONS, opens, strict=True)
    ]
    dataset = _write(tmp_path, bars)
    rebalances = [SESSIONS[0], SESSIONS[3], SESSIONS[6]]
    e = _engine()
    config = e.BacktestConfig(
        costs=FREE, participation=1.0, initial_capital=Decimal("10000000"), lot=1
    )

    result = e.run_backtest(
        dataset, {session: {"aaa": 1.0} for session in rebalances}, config, settle_days=0
    )

    # Entries at the opens of sessions 1, 4, 7: twin returns 10,800/10,000 - 1
    # and 11,200/10,800 - 1.
    twin = [10800 / 10000 - 1, 11200 / 10800 - 1]
    assert [p.value for p in result.period_returns[:2]] == pytest.approx(twin, abs=1e-12)


# --- Lead decisions of 2026-12-08 (ADR-039 Clarifications) ---------------------


def _factored(
    factor_at: Callable[[int], Decimal], volume_at: Callable[[int], int] | None = None
) -> list[SyntheticBar]:
    # aaa flat at 10,000 ADJUSTED; price_factor and volume per session index.
    return [
        SyntheticBar(
            "aaa",
            s,
            Decimal("10000"),
            volume=BIG if volume_at is None else volume_at(i),
            price_factor=factor_at(i),
        )
        for i, s in enumerate(SESSIONS)
    ]


def test_lots_are_raw_and_the_ledger_is_adjusted(tmp_path: Path) -> None:
    # REVISION 2. price_factor 0.5 throughout: adjusted 10,000, raw 20,000.
    # Weight 0.5 of 10,000,000 targets floor(5,000,000 / 20,000) = 250 RAW
    # shares, lotted to 200 raw (= 400 adjusted). Cash 10,000,000 - 200 x
    # 20,000 = 6,000,000; equity at the fill session's close 6,000,000 + 400 x
    # 10,000 = 10,000,000. An adjusted-lot engine would fill 500; a raw ledger
    # marked on the adjusted close would show 8,000,000.
    dataset = _write(tmp_path, _factored(lambda _: Decimal("0.5")))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}})

    buy = _fills(result, "buy")[0]
    assert (buy.session, buy.target_quantity, buy.filled_quantity, buy.reason) == (
        SESSIONS[1],
        250,
        200,
        "lot",
    )
    assert buy.price == Decimal("20000")
    assert result.cash == Decimal("6000000")
    assert result.equity[SESSIONS[1]] == Decimal("10000000")


def test_a_lot_sized_target_survives_an_inexact_price_factor(tmp_path: Path) -> None:
    # Tester HIGH-NEW. price_factor 0.504 throughout: adjusted 5,040, raw
    # 5,040 / 0.504 = 10,000 exactly. Weight 0.1 of 10,000,000 targets
    # 1,000,000 / 10,000 = 100 raw shares, exactly one lot: 100 fill.
    # A round trip through adjusted shares loses it: 100 / 0.504 =
    # 198.41269... adjusted, x 0.504 = 99.99999... raw, floored to 99 and lotted
    # to 0. The raw target must not pass through an inexact conversion.
    dataset = _write(
        tmp_path,
        [
            SyntheticBar("aaa", s, Decimal("5040"), volume=BIG, price_factor=Decimal("0.504"))
            for s in SESSIONS
        ],
    )

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.1}})

    buy = _fills(result, "buy")[0]
    assert (buy.session, buy.target_quantity, buy.filled_quantity, buy.reason) == (
        SESSIONS[1],
        100,
        100,
        None,
    )
    assert buy.price == Decimal("10000")
    assert result.cash == Decimal("9000000")


def test_the_trade_log_carries_adjusted_terms_for_audit(tmp_path: Path) -> None:
    # REVISION 2: beside the raw quantity and price, each trade carries the
    # same in adjusted terms. 200 raw at 20,000 with factor 0.5 is 400
    # adjusted at 10,000; their products agree.
    dataset = _write(tmp_path, _factored(lambda _: Decimal("0.5")))

    buy = _fills(_run(dataset, {SESSIONS[0]: {"aaa": 0.5}}), "buy")[0]

    assert (buy.adjusted_quantity, buy.adjusted_price) == (400, Decimal("10000"))
    assert buy.adjusted_quantity * buy.adjusted_price == buy.filled_quantity * buy.price


def test_a_dataset_with_a_name_off_hose_is_refused(tmp_path: Path) -> None:
    # Rule 3 (Lead B): v1 refuses a dataset whose venue is not HOSE, even for a
    # name the strategy never targets; it never approximates another venue.
    write_dataset(
        tmp_path,
        SyntheticDataset(
            dataset_id=DATASET,
            bars=_flat("aaa", "10000") + _flat("bbb", "10000"),
            spells={n: [(SESSIONS[0], None)] for n in ("aaa", "bbb")},
            exchanges={"bbb": "HNX"},
        ),
    )
    dataset = LocalDatasetProvider(tmp_path).open(DATASET)

    with pytest.raises(ValueError, match="HOSE"):
        _run(dataset, {SESSIONS[0]: {"aaa": 1.0}})


def test_the_ex_date_reference_is_the_restated_close_rounded_to_a_tick(tmp_path: Path) -> None:
    # Rule 4 (Lead D): ref_t = adjusted close_{t-1} / price_factor_t, rounded to
    # the nearest tick. Session 1 is an ex-date: session 0 closes at 20,020
    # adjusted with factor 0.91 (raw 22,000); from session 1 the factor is 1.
    #   ref = 20,020 / 1 = 20,020 -> nearest 50-tick: 20,000; ceiling 21,400.
    #   Session 1 opens at 21,350, one tick under the ceiling: "at", no buy.
    # Mutants: the unrestated raw close 22,000 gives a 23,540 ceiling, and the
    # unrounded 20,020 a 21,421.4 one (71.4 under, more than a tick): both fill.
    bars = [
        SyntheticBar(
            "aaa",
            s,
            Decimal("20020"),
            volume=BIG,
            open=Decimal("21350") if i == 1 else None,
            price_factor=Decimal("0.91") if i == 0 else Decimal("1"),
        )
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}})

    first = _fills(result, "buy")[0]
    assert (first.session, first.filled_quantity, first.reason) == (SESSIONS[1], 0, "lock")


def test_the_buy_and_sell_legs_sum_to_the_round_trip(tmp_path: Path) -> None:
    # Rule 5. Flat 20,000: weight 0.41 buys 200 (4,000,000) and sells them at
    # 4,000,000. Buy leg 0.0015 + 0.001 + 0.0005 = 0.003 (12,000); sell leg
    # 0.0015 + 0.001 + 0.001 + 0.0005 = 0.004 (16,000). Together 0.007, which is
    # COSTS.round_trip: 28,000.
    dataset = _write(tmp_path, _flat("aaa", "20000"))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.41}, SESSIONS[3]: {}}, costs=COSTS)

    assert pytest.approx(0.007) == COSTS.round_trip
    assert result.cash == Decimal("10000000") - Decimal("28000")


def test_the_cap_is_counted_in_adjusted_shares_then_converted_to_raw(tmp_path: Path) -> None:
    # Rule 6, REVISION 2. price_factor 0.5 (raw 20,000); session 0's volume is
    # 2,000 ADJUSTED shares, so participation 0.1 caps at 200 adjusted = 100 raw
    # at the fill bar, against a raw target of 250: 100 fill, reason "cap".
    # Reading the cap as raw (200, lotted target 200 binds first: "lot") or
    # converting the wrong way (400 raw) must not pass.
    dataset = _write(
        tmp_path, _factored(lambda _: Decimal("0.5"), lambda i: 2_000 if i == 0 else BIG)
    )

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}}, participation=0.1)

    buy = _fills(result, "buy")[0]
    assert (buy.target_quantity, buy.filled_quantity, buy.reason) == (250, 100, "cap")


def test_a_holding_keeps_its_adjusted_quantity_across_an_ex_date(tmp_path: Path) -> None:
    # Rule 7, REVISION 2. An invented 2-for-1 bonus at session 6 (factor 0.5
    # before, 1 from it; flat 10,000 adjusted). Session 1 buys 200 raw at 20,000
    # (= 400 adjusted). The ledger keeps 400 adjusted across the ex-date, which
    # is 400 raw once the factor is 1: the exit ordered at rebalance 6 sells all
    # 400 raw at 10,000 at session 7. Nothing is re-floored or traded at the
    # ex-date, and the cash returns to 10,000,000.
    dataset = _write(tmp_path, _factored(lambda i: Decimal("0.5") if i < 6 else Decimal("1")))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 0.5}, SESSIONS[6]: {}})

    filled = [
        (t.session, t.side, t.filled_quantity, t.price) for t in result.trades if t.filled_quantity
    ]
    assert filled == [
        (SESSIONS[1], "buy", 200, Decimal("20000")),
        (SESSIONS[7], "sell", 400, Decimal("10000")),
    ]
    assert result.cash == Decimal("10000000")


@pytest.mark.parametrize(
    "weights",
    [{"aaa": -0.1, "bbb": 0.5}, {"aaa": 0.6, "bbb": 0.5}],
    ids=["negative", "above_one"],
)
def test_weights_negative_or_summing_above_1_are_refused(
    tmp_path: Path, weights: Mapping[str, float]
) -> None:
    # Rule 9: weights are non-negative and sum to at most 1 (long-only, unlevered).
    dataset = _write(tmp_path, _flat("aaa", "10000") + _flat("bbb", "10000"), ("aaa", "bbb"))

    with pytest.raises(ValueError, match=r"(?i)weight"):
        _run(dataset, {SESSIONS[0]: weights})


def test_a_deferred_buy_is_superseded_by_a_newer_rebalance(tmp_path: Path) -> None:
    # M1. aaa is held from session 1 and sold at session 4 (f = 4). Rebalance 3
    # wants bbb 1.0: deferred to session 7 (f+3). Rebalance 5 wants bbb 0.5; its
    # orders are placed at session 6 and cancel the pending 1.0 buy. The newer buy also
    # needs the unsettled proceeds, so it waits for session 7 and fills
    # 0.5 x 10,000,000 / 10,000 = 500: not 1,000, and not 1,500.
    dataset = _write(tmp_path, _flat("aaa", "10000") + _flat("bbb", "10000"), ("aaa", "bbb"))
    targets = {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {"bbb": 1.0}, SESSIONS[5]: {"bbb": 0.5}}

    result = _run(dataset, targets)

    bbb = [
        (t.session, t.filled_quantity)
        for t in _fills(result, "buy")
        if t.instrument_id == "bbb" and t.filled_quantity > 0
    ]
    assert bbb == [(SESSIONS[7], 500)]


def test_a_deferred_buy_is_capped_by_the_volume_of_f_plus_2(tmp_path: Path) -> None:
    # M2. As the T+2 cash case: aaa sold at session 4, the bbb buy deferred to
    # session 7. bbb trades 1,000 at session 6 (f+2, the last session known at
    # the open of 7) and BIG elsewhere: participation 0.1 caps the fill at 100.
    # Reading the signal session 3 or the fill bar 7 would fill 1,000.
    bars = _flat("aaa", "10000") + [
        SyntheticBar("bbb", s, Decimal("10000"), volume=1_000 if i == 6 else BIG)
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars, ("aaa", "bbb"))

    result = _run(
        dataset, {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {"bbb": 1.0}}, participation=0.1
    )

    at7 = [
        t for t in _fills(result, "buy") if t.instrument_id == "bbb" and t.session == SESSIONS[7]
    ]
    assert [(t.target_quantity, t.filled_quantity, t.reason) for t in at7] == [(1000, 100, "cap")]


# --- REVISION 3: orders held in adjusted shares (HIGH-1), M2 for sells ----------


def _split_at_6(i: int) -> Decimal:
    # An invented 2-for-1 split at session 6: factor 0.5 before, 1 from it.
    return Decimal("0.5") if i < 6 else Decimal("1")


@_revision_3(raises=AssertionError)
def test_a_deferred_buy_across_a_split_buys_the_restated_raw_quantity(tmp_path: Path) -> None:
    # HIGH-1 case 1 (Tester's probe). aaa is sold at session 4 (f = 4); bbb,
    # wanted at 1.0 at rebalance 3, is deferred to session 7. bbb splits 2-for-1
    # at session 6 (adjusted flat 10,000: raw 20,000, then 10,000). At session
    # 4 the order is 500 raw = 1,000 ADJUSTED; held in adjusted shares, it is
    # 1,000 raw at session 7's factor 1, for all 10,000,000. A raw quantity
    # carried unrestated buys 500 and leaves 5,000,000 idle.
    bars = _flat("aaa", "10000") + [
        SyntheticBar("bbb", s, Decimal("10000"), volume=BIG, price_factor=_split_at_6(i))
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars, ("aaa", "bbb"))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {"bbb": 1.0}})

    bbb = [
        (t.session, t.filled_quantity, t.price)
        for t in _fills(result, "buy")
        if t.instrument_id == "bbb" and t.filled_quantity > 0
    ]
    assert bbb == [(SESSIONS[7], 1000, Decimal("10000"))]
    assert result.cash == 0


@_revision_3(raises=AssertionError)
def test_a_deferred_exit_across_a_split_sells_the_whole_holding(tmp_path: Path) -> None:
    # HIGH-1 case 2 (Tester's probe). aaa at 0.5 from rebalance 3 buys 200 raw
    # at 20,000 at session 4 (= 400 adjusted). The exit ordered at rebalance 4
    # waits for T+2 until session 7; aaa splits 2-for-1 at session 6. A full
    # exit sells held_adjusted x factor_fill = 400 raw at 10,000: nothing is
    # left and the cash is back to 10,000,000. Today 200 are sold and 200 stay.
    bars = [
        SyntheticBar("aaa", s, Decimal("10000"), volume=BIG, price_factor=_split_at_6(i))
        for i, s in enumerate(SESSIONS)
    ] + _flat("bbb", "10000")
    dataset = _write(tmp_path, bars, ("aaa", "bbb"))

    result = _run(dataset, {SESSIONS[3]: {"aaa": 0.5}, SESSIONS[4]: {}})

    sold = [
        (t.session, t.filled_quantity, t.price) for t in _fills(result, "sell") if t.filled_quantity
    ]
    assert sold == [(SESSIONS[7], 400, Decimal("10000"))]
    assert result.cash == Decimal("10000000")


def test_a_deferred_sell_is_capped_by_the_volume_of_f_plus_2(tmp_path: Path) -> None:
    # M2 for sells (REVISION 3; the engine at b80bc7d already does it, so this
    # is a guard, not an xfail). aaa at 0.5 from rebalance 3 buys 500 at the
    # open of session 4 (f = 4); the exit ordered at rebalance 4 waits for T+2
    # until session 7. aaa trades 1,000 at session 6 (f+2) and BIG elsewhere:
    # participation 0.1 caps the deferred sale at 100. The signal session 4 or
    # the fill bar 7 would let all 500 go.
    bars = [
        SyntheticBar("aaa", s, Decimal("10000"), volume=1_000 if i == 6 else BIG)
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars)

    result = _run(dataset, {SESSIONS[3]: {"aaa": 0.5}, SESSIONS[4]: {}}, participation=0.1)

    at7 = [t for t in _fills(result, "sell") if t.session == SESSIONS[7]]
    assert [(t.target_quantity, t.filled_quantity, t.reason) for t in at7] == [(500, 100, "cap")]
