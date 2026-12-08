"""ADR-037's one cost model, split per leg for the backtester (ADR-039 rule 5)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from personal_quant.analytics.calibration import CostModel
from personal_quant.backtesting.costs import LegCosts

COSTS = CostModel(buy_fee=0.0015, sell_fee=0.0015, sell_tax=0.001, spread=0.002, slippage=0.0005)


def test_a_buy_pays_its_fee_half_the_spread_and_slippage() -> None:
    assert LegCosts.of(COSTS).buy == Decimal("0.003")


def test_a_sell_also_pays_the_sell_tax() -> None:
    # 0.0015 + 0.001 + 0.002/2 + 0.0005
    assert LegCosts.of(COSTS).sell == Decimal("0.004")


def test_the_two_legs_sum_to_the_round_trip() -> None:
    legs = LegCosts.of(COSTS)

    assert float(legs.buy + legs.sell) == pytest.approx(COSTS.round_trip)


def test_the_cost_of_a_notional_is_exact_in_decimal() -> None:
    legs = LegCosts.of(COSTS)

    assert legs.on_buy(Decimal("4000000")) == Decimal("12000")
    assert legs.on_sell(Decimal("4400000")) == Decimal("17600")


@pytest.mark.parametrize("field", ["buy_fee", "sell_fee", "sell_tax", "spread", "slippage"])
def test_a_figure_of_none_is_refused_by_name(field: str) -> None:
    figures = {
        "buy_fee": 0.0,
        "sell_fee": 0.0,
        "sell_tax": 0.0,
        "spread": 0.0,
        "slippage": 0.0,
        field: None,
    }

    with pytest.raises(ValueError, match=field):
        LegCosts.of(CostModel(**figures))


def test_a_negative_figure_is_refused() -> None:
    with pytest.raises(ValueError, match="spread"):
        LegCosts.of(CostModel(buy_fee=0, sell_fee=0, sell_tax=0, spread=-0.001, slippage=0))
