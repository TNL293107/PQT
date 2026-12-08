"""The venue rules a fill is judged by: ticks, the daily band and the lock (ADR-039 rules 3-4).

The schedules are copies of the backend's domain rules, so the backtester and
the bar inspector agree on what a venue could print:

* ticks from ``TickSchedule.cs`` — HOSE quotes in 10 below 10,000, 50 from
  10,000 and 100 from 50,000, and a computed price is rounded to the
  **nearest** tick, an exact half tick up;
* the band from ``PriceLimit.cs`` — HOSE's statutory ±7% of the reference.

v1 trades HOSE only (rule 3). Any other venue is refused, not approximated.

Everything here works on **raw** prices: bands and ticks apply to traded
prices, and the dataset's bars are adjusted. The engine converts with the
bar's ``price_factor`` before it asks.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

__all__ = [
    "HOSE",
    "Band",
    "UnsupportedVenueError",
    "VenueRules",
    "reference_price",
    "venue_rules",
]

_AT_TICKS = 1
"""A price within this many ticks of a band edge is "at" it: a lock (rule 4)."""

_NEAR_TICKS = 2
"""A fill within this many ticks of a band edge is flagged for checking (rule 4)."""


class UnsupportedVenueError(ValueError):
    """A venue v1 does not trade (ADR-039 rule 3)."""


@dataclass(frozen=True, slots=True)
class Band:
    """One session's raw price band, with the tick at each edge."""

    floor: Decimal
    ceiling: Decimal
    floor_tick: Decimal
    ceiling_tick: Decimal

    def __post_init__(self) -> None:
        """Refuse a band whose floor is above its ceiling.

        Raises:
            ValueError: The band is inverted.
        """
        if self.floor > self.ceiling:
            raise ValueError(f"A band's floor {self.floor} is above its ceiling {self.ceiling}.")

    def at_ceiling(self, price: Decimal) -> bool:
        """Report whether a raw price is at the ceiling: within one tick of it."""
        return self.ceiling - price <= _AT_TICKS * self.ceiling_tick

    def at_floor(self, price: Decimal) -> bool:
        """Report whether a raw price is at the floor: within one tick of it."""
        return price - self.floor <= _AT_TICKS * self.floor_tick

    def near(self, price: Decimal) -> bool:
        """Report whether a raw price is within two ticks of either edge."""
        return (
            self.ceiling - price <= _NEAR_TICKS * self.ceiling_tick
            or price - self.floor <= _NEAR_TICKS * self.floor_tick
        )


@dataclass(frozen=True, slots=True)
class VenueRules:
    """A venue's equity tick schedule and daily price limit."""

    code: str
    ticks: tuple[tuple[Decimal, Decimal], ...]
    """``(from, tick)`` pairs, lowest ``from`` first."""
    limit: Decimal
    """The band as a fraction of the reference: 0.07 is ±7%."""

    def tick_at(self, price: Decimal) -> Decimal:
        """Return the tick a positive raw price is quoted in.

        Raises:
            ValueError: The price is not positive.
        """
        if price <= 0:
            raise ValueError(f"A tick is only defined for a positive price, not {price}.")

        return next(tick for start, tick in reversed(self.ticks) if price >= start)

    def round_to_tick(self, price: Decimal) -> Decimal:
        """Round a raw price to the nearest tick of its band, an exact half tick up."""
        return self._to_tick(price, ROUND_HALF_UP)

    def band(self, reference: Decimal) -> Band:
        """Return the band around a raw reference, each edge kept on a tick inside it.

        Args:
            reference: The session's raw reference price.

        Returns:
            The floor rounded up and the ceiling rounded down to a tick, so
            both are prices the venue could print within the limit.
        """
        ceiling = self._to_tick(reference * (1 + self.limit), ROUND_FLOOR)
        floor = self._to_tick(reference * (1 - self.limit), ROUND_CEILING)

        return Band(
            floor=floor,
            ceiling=ceiling,
            floor_tick=self.tick_at(floor),
            ceiling_tick=self.tick_at(ceiling),
        )

    def _to_tick(self, price: Decimal, rounding: str) -> Decimal:
        # The band is chosen by the unrounded price, as TickSchedule.cs does.
        tick = self.tick_at(price)
        return (price / tick).quantize(Decimal(1), rounding=rounding) * tick


HOSE = VenueRules(
    code="HOSE",
    ticks=(
        (Decimal(0), Decimal(10)),
        (Decimal(10_000), Decimal(50)),
        (Decimal(50_000), Decimal(100)),
    ),
    limit=Decimal("0.07"),
)

_VENUES = {HOSE.code: HOSE}


def venue_rules(code: str) -> VenueRules:
    """Return the rules of a venue v1 trades.

    Raises:
        UnsupportedVenueError: The venue is not HOSE (ADR-039 rule 3).
    """
    try:
        return _VENUES[code]
    except KeyError:
        raise UnsupportedVenueError(
            f"v1 trades HOSE names only (ADR-039 rule 3); {code} is refused, not approximated."
        ) from None


def reference_price(
    previous_adjusted_close: Decimal, price_factor: Decimal | None, rules: VenueRules = HOSE
) -> Decimal:
    """Return a session's raw reference: the previous close restated for entitlements.

    The previous adjusted close divided by this session's ``price_factor`` is
    the previous raw close restated for any entitlement since, which is what
    the exchange publishes on an ex-date; it is rounded to the nearest tick
    (Lead decision D, 2026-12-08).

    Args:
        previous_adjusted_close: The adjusted close of the session before.
        price_factor: This session's factor (adjusted = raw x factor);
            ``None`` reads as 1.
        rules: The venue's rules.

    Raises:
        ValueError: The factor is not positive.
    """
    factor = Decimal(1) if price_factor is None else price_factor

    if factor <= 0:
        raise ValueError(f"A price_factor must be positive, not {factor}.")

    return rules.round_to_tick(previous_adjusted_close / factor)
