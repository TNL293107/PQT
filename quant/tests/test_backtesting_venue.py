"""HOSE ticks, bands and the lock test the backtester judges fills by (ADR-039 rules 3-4).

The tick schedule mirrors ``TickSchedule.cs`` and the band ``PriceLimit.cs``;
the numbers are the schedules' own boundaries, not market prices (ADR-041).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from personal_quant.backtesting.venue import (
    HOSE,
    Band,
    UnsupportedVenueError,
    reference_price,
    venue_rules,
)


@pytest.mark.parametrize(
    ("price", "tick"),
    [("9990", "10"), ("10000", "50"), ("49950", "50"), ("50000", "100"), ("120000", "100")],
)
def test_the_hose_tick_follows_its_price_band(price: str, tick: str) -> None:
    assert HOSE.tick_at(Decimal(price)) == Decimal(tick)


@pytest.mark.parametrize(
    ("price", "rounded"),
    [
        ("40434.78", "40450"),  # TickSchedule's FPT example: nearest, not down
        ("28933", "28950"),
        ("97928", "97900"),
        ("49980", "50000"),  # the band is chosen by the unrounded price
        ("10025", "10050"),  # an exact half tick rounds up
    ],
)
def test_a_price_rounds_to_the_nearest_tick(price: str, rounded: str) -> None:
    assert HOSE.round_to_tick(Decimal(price)) == Decimal(rounded)


def test_a_tick_needs_a_positive_price() -> None:
    with pytest.raises(ValueError, match="positive"):
        HOSE.tick_at(Decimal(0))


def test_only_hose_is_supported_in_v1() -> None:
    assert venue_rules("HOSE") is HOSE
    with pytest.raises(UnsupportedVenueError, match="HNX"):
        venue_rules("HNX")


def test_the_band_is_the_reference_plus_or_minus_seven_percent_on_ticks() -> None:
    band = HOSE.band(Decimal("20000"))

    assert (band.floor, band.ceiling) == (Decimal("18600"), Decimal("21400"))


def test_a_band_edge_off_the_tick_grid_stays_inside_the_band() -> None:
    # 10,050 x 1.07 = 10,753.5 -> 10,750 (down); x 0.93 = 9,346.5 -> 9,350 (up).
    band = HOSE.band(Decimal("10050"))

    assert (band.floor, band.ceiling) == (Decimal("9350"), Decimal("10750"))


def test_at_means_within_one_tick_of_an_edge() -> None:
    band = HOSE.band(Decimal("20000"))

    assert band.at_ceiling(Decimal("21400"))
    assert band.at_ceiling(Decimal("21350"))
    assert not band.at_ceiling(Decimal("21300"))
    assert band.at_floor(Decimal("18600"))
    assert band.at_floor(Decimal("18650"))
    assert not band.at_floor(Decimal("18700"))


def test_near_means_within_two_ticks_of_either_edge() -> None:
    band = HOSE.band(Decimal("20000"))

    assert band.near(Decimal("21300"))
    assert band.near(Decimal("18700"))
    assert not band.near(Decimal("21250"))
    assert not band.near(Decimal("20000"))


def test_a_band_must_be_ordered() -> None:
    with pytest.raises(ValueError, match="floor"):
        Band(floor=Decimal(2), ceiling=Decimal(1), floor_tick=Decimal(1), ceiling_tick=Decimal(1))


def test_the_reference_is_the_previous_adjusted_close_restated_raw_on_a_tick() -> None:
    # Lead decision (D): ref_t = adjusted close_{t-1} / price_factor_t, to the nearest tick.
    assert reference_price(Decimal("8000"), Decimal("0.4")) == Decimal("20000")
    assert reference_price(Decimal("16173.912"), Decimal("0.4")) == Decimal("40450")
    assert reference_price(Decimal("20000"), None) == Decimal("20000")


def test_a_non_positive_factor_is_refused() -> None:
    with pytest.raises(ValueError, match="price_factor"):
        reference_price(Decimal("20000"), Decimal(0))
