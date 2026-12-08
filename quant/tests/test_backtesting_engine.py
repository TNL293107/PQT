"""The engine behaviour Lead's sprint 12 decisions add to ADR-039 (revision 2, 2026-12-08).

* Trades are logged in exchange terms with their adjusted quantity and price.
* A dataset holding a name not listed on HOSE is refused (decision B, rule 3).
* A deferred order filling at f+3 is capped by the volume of f+2 (decision M2).
* The dataset reader carries each bar's ``price_factor`` (rule 4).

Every number is invented (ADR-041).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from personal_quant.analytics.calibration import CostModel
from personal_quant.backtesting.engine import BacktestConfig, BacktestResult, run_backtest
from personal_quant.backtesting.venue import UnsupportedVenueError
from personal_quant.research.datasets import CanonicalDataset, LocalDatasetProvider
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
