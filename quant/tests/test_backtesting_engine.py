"""The engine behaviour Lead's sprint 12 decisions add to ADR-039 (revision 2, 2026-12-08).

* Trades are logged in exchange terms with their adjusted quantity and price.
* A dataset holding a name not listed on HOSE is refused (decision B, rule 3).
* A deferred order filling at f+3 is capped by the volume of f+2 (decision M2).
* The dataset reader carries each bar's ``price_factor`` (rule 4).
* An order deferred across an ex-date keeps its size in adjusted shares (revision 3).
* The experiment is ``backtest/{dataset_id}/{constructor}``, Domain-valid (revision 3).

Every number is invented (ADR-041).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from personal_quant.analytics.calibration import CostModel
from personal_quant.backtesting.engine import (
    BacktestConfig,
    BacktestResult,
    experiment_name,
    run_backtest,
)
from personal_quant.backtesting.venue import UnsupportedVenueError
from personal_quant.research.datasets import CanonicalDataset, LocalDatasetProvider
from personal_quant.research.history import PointInTimeHistory
from personal_quant.research.protocols import Lookback
from synthetic import SyntheticBar, SyntheticDataset, weekdays, write_dataset

SESSIONS = weekdays(date(2027, 1, 4), 12)
DATASET = "c1d2e3f405162738"
BIG = 10_000_000
FREE = CostModel(buy_fee=0.0, sell_fee=0.0, sell_tax=0.0, spread=0.0, slippage=0.0)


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
    targets: dict[date, dict[str, float]],
    participation: float = 1.0,
) -> BacktestResult:
    config = BacktestConfig(
        costs=FREE, participation=participation, initial_capital=Decimal("10000000")
    )
    return run_backtest(dataset, targets, config)


def test_a_trade_records_raw_terms_and_its_adjusted_audit_pair(tmp_path: Path) -> None:
    # price_factor 0.5: adjusted 10,000 is raw 20,000. Weight 0.5 of 10,000,000
    # is 250 raw shares, lotted to 200 raw = 400 adjusted. Cash falls by
    # 200 x 20,000 = 4,000,000 and the holding is marked at 400 x 10,000, so
    # equity right after the fill is unchanged.
    half = Decimal("0.5")
    bars = [
        SyntheticBar("aaa", s, Decimal("10000"), volume=BIG, price_factor=half) for s in SESSIONS
    ]
    result = _run(_write(tmp_path, bars), {SESSIONS[0]: {"aaa": 0.5}})

    buy = next(t for t in result.trades if t.side == "buy")
    assert (buy.filled_quantity, buy.price) == (Decimal(200), Decimal(20000))
    assert (buy.adjusted_quantity, buy.adjusted_price) == (Decimal(400), Decimal(10000))
    assert buy.adjusted_quantity * buy.adjusted_price == buy.filled_quantity * buy.price
    assert result.cash == Decimal("6000000")
    assert result.equity[SESSIONS[1]] == Decimal("10000000")


def test_a_dataset_with_a_name_off_hose_is_refused(tmp_path: Path) -> None:
    dataset = _write(tmp_path, [SyntheticBar("aaa", s, Decimal("10000")) for s in SESSIONS])
    manifest = dataset.manifest
    moved = replace(
        manifest,
        instruments=tuple(replace(i, exchange="HNX") for i in manifest.instruments),
    )
    bars = [bar for name in ("aaa",) for bar in dataset.bars_of(name).values()]
    off_hose = CanonicalDataset(moved, bars)

    with pytest.raises(UnsupportedVenueError, match="HOSE"):
        _run(off_hose, {SESSIONS[0]: {"aaa": 0.5}})


@pytest.mark.parametrize(
    ("signal_volume", "f2_volume", "filled", "reason"),
    [(BIG, 1_000, 100, "cap"), (1_000, BIG, 1_000, None)],
    ids=["f2_binds", "signal_ignored"],
)
def test_a_deferred_buy_is_capped_by_the_volume_of_f_plus_2(
    tmp_path: Path, signal_volume: int, f2_volume: int, filled: int, reason: str | None
) -> None:
    # aaa is sold at the open of session 4 (f = 4); bbb, wanted at rebalance 3,
    # waits for that cash until the open of session 7 (f+3). Its cap reads
    # session 6's volume (f+2), the last known at that open, not session 3's.
    bbb_volume = {3: signal_volume, 6: f2_volume}
    bars = [SyntheticBar("aaa", s, Decimal("10000"), volume=BIG) for s in SESSIONS] + [
        SyntheticBar("bbb", s, Decimal("10000"), volume=bbb_volume.get(i, BIG))
        for i, s in enumerate(SESSIONS)
    ]
    dataset = _write(tmp_path, bars, ("aaa", "bbb"))

    result = _run(
        dataset, {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {"bbb": 1.0}}, participation=0.1
    )

    at7 = [t for t in result.trades if t.instrument_id == "bbb" and t.session == SESSIONS[7]]
    assert [(t.filled_quantity, t.reason) for t in at7] == [(Decimal(filled), reason)]


def test_the_reader_carries_each_bars_price_factor(tmp_path: Path) -> None:
    bars = [
        SyntheticBar("aaa", s, Decimal("8000"), price_factor=Decimal("0.4") if i < 2 else None)
        for i, s in enumerate(SESSIONS[:4])
    ]
    read = _write(tmp_path, bars).bars_of("aaa")

    assert [read[s].price_factor for s in SESSIONS[:4]] == [
        Decimal("0.4"),
        Decimal("0.4"),
        Decimal(1),
        Decimal(1),
    ]


# --- Revision 3: orders held in adjusted shares across an ex-date ---------------


def _bonus_at(name: str, ex: int, volume: int = BIG) -> list[SyntheticBar]:
    # An invented 2-for-1 bonus at session ``ex``: adjusted flat at 10,000, so
    # raw 20,000 before the ex-date and 10,000 from it; no market move.
    return [
        SyntheticBar(
            name,
            s,
            Decimal("10000"),
            volume=volume,
            price_factor=Decimal("0.5") if i < ex else Decimal("1"),
        )
        for i, s in enumerate(SESSIONS)
    ]


def test_a_buy_deferred_across_an_ex_date_buys_the_whole_target(tmp_path: Path) -> None:
    # aaa is sold at the open of session 4; the bbb buy placed there (raw
    # 20,000: 500 raw = 1,000 adjusted) waits for that cash until session 7,
    # after bbb's bonus at session 5. It must buy 1,000 raw at 10,000, not the
    # 500 raw the placement bar implied, which would leave half the cash idle.
    bars = [SyntheticBar("aaa", s, Decimal("10000"), volume=BIG) for s in SESSIONS]
    dataset = _write(tmp_path, bars + _bonus_at("bbb", 5), ("aaa", "bbb"))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {"bbb": 1.0}})

    filled = [t for t in result.trades if t.instrument_id == "bbb" and t.filled_quantity > 0]
    assert [(t.session, t.filled_quantity, t.price) for t in filled] == [
        (SESSIONS[7], Decimal(1000), Decimal(10000))
    ]
    assert result.cash == 0


def test_a_sell_deferred_across_an_ex_date_sells_the_whole_holding(tmp_path: Path) -> None:
    # Bought at session 1 at raw 20,000: 500 raw = 1,000 adjusted. The exit
    # ordered at rebalance 1 waits for T+2 until session 4, after the bonus at
    # session 3; it must sell all 1,000 raw, not the 500 raw held at placement.
    dataset = _write(tmp_path, _bonus_at("aaa", 3))

    result = _run(dataset, {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[1]: {}})

    sold = [t for t in result.trades if t.side == "sell" and t.filled_quantity > 0]
    assert [(t.session, t.filled_quantity) for t in sold] == [(SESSIONS[4], Decimal(1000))]
    assert result.cash == Decimal("10000000")
    assert result.equity[SESSIONS[-1]] == Decimal("10000000")


# --- Revision 3: the experiment name ------------------------------------------


@pytest.mark.parametrize(
    ("constructor", "name"),
    [
        ("TopQuantile", "backtest/c1d2e3f405162738/top_quantile"),
        ("Equal", "backtest/c1d2e3f405162738/equal"),
        ("top_quantile", "backtest/c1d2e3f405162738/top_quantile"),
        ("HTTPServer", "backtest/c1d2e3f405162738/http_server"),
        (None, "backtest/c1d2e3f405162738/fixed_targets"),
    ],
)
def test_the_experiment_is_named_in_the_domains_alphabet(
    constructor: str | None, name: str
) -> None:
    assert experiment_name(DATASET, constructor) == name


def test_a_constructor_the_domain_cannot_name_is_refused() -> None:
    with pytest.raises(ValueError, match="experiment"):
        experiment_name(DATASET, "Top Quantile!")


def test_a_weight_function_without_a_constructor_is_refused(tmp_path: Path) -> None:
    dataset = _write(tmp_path, [SyntheticBar("aaa", s, Decimal("10000")) for s in SESSIONS])
    config = BacktestConfig(costs=FREE, participation=1.0, initial_capital=Decimal("10000000"))

    def weigh(history: PointInTimeHistory) -> dict[str, float]:
        return {"aaa": 0.5}

    with pytest.raises(ValueError, match="constructor"):
        run_backtest(dataset, weigh, config, rebalances=[SESSIONS[0]], lookback=Lookback(1))


def test_trade_numbers_are_plain_decimals(tmp_path: Path) -> None:
    # Lead (revision 3): one type, Decimal, normalised to plain notation, so a
    # trade never reads 2E+4.
    bars = [SyntheticBar("aaa", s, Decimal("20000"), volume=BIG) for s in SESSIONS]
    buy = next(
        t
        for t in _run(_write(tmp_path, bars), {SESSIONS[0]: {"aaa": 0.5}}).trades
        if t.side == "buy"
    )

    numbers = (buy.target_quantity, buy.filled_quantity, buy.price, buy.adjusted_price)
    assert [str(n) for n in numbers] == ["250", "200", "20000", "20000"]
    assert str(buy.adjusted_quantity) == "200"


def test_an_exit_after_a_cash_dividend_sells_the_fractional_raw_shares(tmp_path: Path) -> None:
    # An invented cash dividend at session 3: factor 0.95 before it, 1 from it,
    # adjusted flat at 9,500 (raw 10,000 before). 1,000 raw bought at session 1
    # are 1,000 / 0.95 adjusted: the dividend reinvested in the adjusted ledger.
    # The exit at session 4 sells all of them, 1,052.63... raw at 9,500, so the
    # cash is the 10,000,000 the position is worth, and the trade says fractional.
    bars = [
        SyntheticBar(
            "aaa",
            s,
            Decimal("9500"),
            volume=BIG,
            price_factor=Decimal("0.95") if i < 3 else Decimal("1"),
        )
        for i, s in enumerate(SESSIONS)
    ]
    result = _run(_write(tmp_path, bars), {SESSIONS[0]: {"aaa": 1.0}, SESSIONS[3]: {}})

    sale = next(t for t in result.trades if t.side == "sell" and t.filled_quantity > 0)
    assert sale.session == SESSIONS[4]
    assert sale.filled_quantity == Decimal(1000) / Decimal("0.95")
    assert "fractional" in sale.flags
    assert abs(result.cash - Decimal("10000000")) < Decimal("1e-12")


# --- HIGH-NEW: no floor after a round trip through price_factor ---------------


def _factored(tmp_path: Path, factor: Decimal, raw: Decimal = Decimal(10000)) -> CanonicalDataset:
    # A flat raw price under a constant factor: adjusted = raw x factor.
    bars = [SyntheticBar("aaa", s, raw * factor, volume=BIG, price_factor=factor) for s in SESSIONS]
    return _write(tmp_path, bars)


def _in_memory(template: CanonicalDataset, factor: Decimal, raw: Decimal) -> CanonicalDataset:
    # The template's manifest with new bars, without writing a build per case.
    bars = [
        replace(
            bar,
            open=raw * factor,
            high=raw * factor,
            low=raw * factor,
            close=raw * factor,
            price_factor=factor,
        )
        for bar in template.bars_of("aaa").values()
    ]
    return CanonicalDataset(template.manifest, bars)


def test_a_factor_of_0_504_buys_the_whole_lot(tmp_path: Path) -> None:
    # Tester's case: 0.1 x 10,000,000 / raw 10,000 = 100 shares exactly. Sizing
    # in adjusted shares and multiplying back by 0.504 gave 99.99...9, floored
    # to 99, then to no lot at all.
    result = _run(_factored(tmp_path, Decimal("0.504")), {SESSIONS[0]: {"aaa": 0.1}})

    buy = next(t for t in result.trades if t.side == "buy")
    assert (buy.filled_quantity, buy.reason) == (Decimal(100), None)


def test_a_holding_bought_under_a_factor_is_sold_whole_and_not_fractional(tmp_path: Path) -> None:
    result = _run(
        _factored(tmp_path, Decimal("0.504")), {SESSIONS[0]: {"aaa": 0.1}, SESSIONS[3]: {}}
    )

    sale = next(t for t in result.trades if t.side == "sell" and t.filled_quantity > 0)
    assert sale.filled_quantity == Decimal(100)
    assert "fractional" not in sale.flags
    assert result.cash == Decimal("10000000")


@pytest.mark.parametrize("raw", ["10000", "9990", "12350", "51200"])
def test_lots_match_the_direct_raw_formula_over_a_grid_of_factors(tmp_path: Path, raw: str) -> None:
    # Every factor 0.500..0.999 by 0.001, three weights: the filled quantity is
    # floor(w x equity / raw open) floored to the lot, computed on raw directly.
    template = _factored(tmp_path, Decimal(1), Decimal(raw))
    capital = Decimal("10000000")
    wrong = []

    for step in range(500, 1000):
        factor = Decimal(step) / 1000
        dataset = _in_memory(template, factor, Decimal(raw))

        for weight in (0.1, 0.33, 0.5):
            result = _run(dataset, {SESSIONS[0]: {"aaa": weight}})
            buy = next(t for t in result.trades if t.side == "buy")
            whole = (Decimal(str(weight)) * capital / Decimal(raw)).to_integral_value(
                rounding="ROUND_FLOOR"
            )
            expected = whole // 100 * 100

            if buy.filled_quantity != expected or "fractional" in buy.flags:
                wrong.append((factor, weight, buy.filled_quantity, expected))

    assert wrong == []


def test_result_cash_and_equity_are_plain(tmp_path: Path) -> None:
    result = _run(_factored(tmp_path, Decimal("0.504")), {SESSIONS[0]: {"aaa": 0.1}})

    assert "E" not in str(result.cash)
    assert all("E" not in str(value) for value in result.equity.values())
