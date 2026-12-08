"""ADR-037's cost model, split per leg (ADR-039 rule 5).

There is one cost model in the system: :class:`~personal_quant.analytics.calibration.CostModel`.
The backtester charges it per leg on each fill's notional:

* a buy pays ``buy_fee + spread/2 + slippage``;
* a sell pays ``sell_fee + sell_tax + spread/2 + slippage``.

The two legs sum to ``CostModel.round_trip``. A model with any figure ``None``
is refused, never defaulted. The figures are converted to :class:`Decimal`
through their shortest repr, so 0.0015 is 0.0015 and cash stays exact.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from decimal import Decimal

from personal_quant.analytics.calibration import CostModel

__all__ = ["LegCosts"]


@dataclass(frozen=True, slots=True)
class LegCosts:
    """The cost of each leg as a fraction of its notional."""

    buy: Decimal
    sell: Decimal

    @classmethod
    def of(cls, costs: CostModel) -> LegCosts:
        """Split a cost model into its buy and sell legs.

        Raises:
            ValueError: A figure is ``None`` or negative; the message names it.
        """
        figures: dict[str, Decimal] = {}

        for item in fields(costs):
            value = getattr(costs, item.name)

            if value is None:
                raise ValueError(
                    f"The cost model's {item.name} is None; a backtest is refused, not "
                    "defaulted (ADR-039 rule 5)."
                )

            figure = Decimal(repr(float(value)))

            if figure < 0:
                raise ValueError(f"The cost model's {item.name} is negative: {value}.")

            figures[item.name] = figure

        half_spread = figures["spread"] / 2
        return cls(
            buy=figures["buy_fee"] + half_spread + figures["slippage"],
            sell=figures["sell_fee"] + figures["sell_tax"] + half_spread + figures["slippage"],
        )

    def on_buy(self, notional: Decimal) -> Decimal:
        """Return what a buy of this notional pays."""
        return notional * self.buy

    def on_sell(self, notional: Decimal) -> Decimal:
        """Return what a sell of this notional pays."""
        return notional * self.sell
