"""The backtester's ledger: cash, T+2 releases and holdings in raw lots (ADR-039 rules 2 and 7).

Moved out of :mod:`~personal_quant.backtesting.engine` unchanged, to keep each
file under the project's 800-line limit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

__all__ = ["Book", "Lot", "cash_due", "shares_due"]


@dataclass(frozen=True, slots=True)
class Lot:
    """A batch of shares as the exchange counts them: raw, at the factor they were bought at."""

    raw: Decimal
    factor: Decimal
    usable: int  # session index from which T+2 lets it be sold

    def raw_at(self, factor: Decimal) -> Decimal:
        """The batch in raw shares at another factor: multiplied first, exact when unchanged."""
        return self.raw if factor == self.factor else self.raw * factor / self.factor


@dataclass(slots=True)
class Book:
    """Cash and holdings, with what T+2 has not yet released.

    Holdings are kept in raw shares with the factor they were bought at, not as
    adjusted shares (raw / factor): converting back would round-trip through a
    division at 28 digits and floor 100 shares to 99.99...9 (HIGH-NEW). The
    adjusted quantity is ``raw / factor``, and valuation multiplies first.
    """

    settled: Decimal
    pending: list[tuple[Decimal, int]] = field(default_factory=list)  # (cash, usable from)
    holdings: dict[str, list[Lot]] = field(default_factory=dict)

    def release(self, index: int) -> None:
        """Settle the sale cash that T+2 releases by session ``index``."""
        self.settled += sum((cash for cash, usable in self.pending if usable <= index), Decimal(0))
        self.pending = [(cash, usable) for cash, usable in self.pending if usable > index]

    def cash(self) -> Decimal:
        """Settled and unsettled cash together."""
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
        """Cash usable at session ``index``: settled, plus what T+2 has released by then."""
        return self.settled + sum(
            (cash for cash, usable in self.pending if usable <= index), Decimal(0)
        )

    def credit(self, cash: Decimal, usable: int, index: int) -> None:
        """Credit sale cash, settled now if usable at ``index``, else held until ``usable``."""
        if usable <= index:
            self.settled += cash
        else:
            self.pending.append((cash, usable))

    def add(self, name: str, raw: Decimal, factor: Decimal, usable: int) -> None:
        """Add a bought batch of raw shares at its factor, sellable from ``usable``."""
        self.holdings.setdefault(name, []).append(Lot(raw, factor, usable))

    def take(self, name: str, raw: Decimal, factor: Decimal) -> None:
        """Remove ``raw`` shares at ``factor``, oldest batch first."""
        # Oldest first, in raw shares at ``factor``; the caller has checked they suffice.
        left = raw
        kept: list[Lot] = []

        for lot in sorted(self.holdings.get(name, ()), key=lambda batch: batch.usable):
            here = lot.raw_at(factor)
            used = min(here, left)
            left -= used

            if here - used > 0:
                kept.append(Lot(here - used, factor, lot.usable))

        self.holdings[name] = kept

        if not kept:
            del self.holdings[name]


def shares_due(book: Book, name: str, raw: Decimal, factor: Decimal, i: int) -> int:
    """The first session index at which ``raw`` shares of ``name`` at ``factor`` are sellable."""
    total = Decimal(0)

    for lot in sorted(book.holdings.get(name, ()), key=lambda batch: batch.usable):
        total += lot.raw_at(factor)

        if total >= raw:
            return max(lot.usable, i)

    return i


def cash_due(book: Book, cost: Decimal, i: int) -> int | None:
    """The first session index at which settled plus released cash covers ``cost``."""
    for usable in sorted({usable for _, usable in book.pending}):
        if book.usable_cash(usable) >= cost:
            return max(usable, i)

    return None
