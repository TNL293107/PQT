"""Sprint 12 acceptance for the backtester (ADR-039), written by QA + QC before the code.

Every test is ``xfail(strict=True)`` until Dev's backtester lands: each fails
today because the module below does not exist, and a strict xfail turns red
the moment one passes, so Dev removes the marker as each rule is built. Every
number is invented (ADR-041); none is a real price.

Proposed minimal interface, in ``personal_quant.backtesting.engine``. Change the
names only by agreement with QA + QC, so these stay the oracle:

* ``BacktestConfig(costs: CostModel, participation: float, initial_capital:
  Decimal, lot: int = 100)``. ``participation`` is a fraction of the signal
  session's volume (ADR-039 rule 6); ``lot`` 1 turns lots off for the
  reconciliation. A target quantity is ``floor(weight x capital-at-t / raw
  open-of-the-fill-bar)`` before lots, the cap and cash.
* ``run_backtest(dataset, targets, config, *, settle_days=3) -> BacktestResult``.
  ``settle_days`` is how many sessions after a fill its shares and cash are
  usable (3: the open of f+3, ADR-039 rule 2); the reconciliation passes 0.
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
  ``target_quantity``, ``filled_quantity``, ``price`` (the raw fill price),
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
from collections.abc import Mapping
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

pytestmark = pytest.mark.xfail(
    strict=True,
    reason="sprint 12 backtester not built yet (ADR-039)",
    # ImportError only: an engine that imports but computes wrongly must go red.
    raises=ImportError,
)

SESSIONS = weekdays(date(2027, 1, 4), 12)
DATASET = "b0a1c2d3e4f50617"
BIG = 10_000_000  # volume: the cap never binds unless a test lowers it

# The engine module does not exist until Dev builds it, so its result and
# config are typed Any here; the asserts below are the contract.
Result = Any

FREE = CostModel(buy_fee=0.0, sell_fee=0.0, sell_tax=0.0, spread=0.0, slippage=0.0)
COSTS = CostModel(buy_fee=0.0015, sell_fee=0.0015, sell_tax=0.001, spread=0.002, slippage=0.0005)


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
    assert first.price == Decimal("21350")  # the trade log carries the RAW price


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


def test_a_strategy_reading_a_bar_after_t_is_refused(tmp_path: Path) -> None:
    # Rule 1: the signal is computed through the harness. A target that names a
    # session not in the dataset's rebalance grid, or a weight function reading
    # t+1, is refused; here: a target dated after the last session.
    dataset = _write(tmp_path, _flat("aaa", "10000"))
    with pytest.raises((LookAheadError, ValueError)):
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

    with pytest.raises(LookAheadError):
        e.run_backtest(dataset, peek, config, rebalances=[SESSIONS[1]], lookback=Lookback(2))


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
