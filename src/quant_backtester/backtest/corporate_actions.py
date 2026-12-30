"""What a corporate action did to the book, as a record keeps it.

A split changes a quantity without a trade: no order was sent, no price was
paid and no cost was charged. Read from the fills alone, a book that went from
70 shares to 140 overnight would be unexplained. These two objects are the
explanation, one per thing that happens:

- :class:`SplitBooked`: the shares were multiplied by the ratio at the
  execution instant of the first session on or after the ex-date, before any
  order of that session. The average cost was divided by it, and no cash moved;
- :class:`FractionPaid`: what the split left below a whole lot was paid in cash
  at the first opening price printed from then on. It pays no commission,
  spread or slippage: it is a payment, not an order.

The conventions are the project's, not a broker's: a real account is paid its
fraction some days later, at a price the issuer or the intermediary sets.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from quant_backtester.numbers import require_finite_positive
from quant_backtester.signals.types import require_identifier


def _require_aware(instant: datetime) -> None:
    """Raise unless ``instant`` is a timezone-aware datetime."""
    if not isinstance(instant, datetime) or instant.tzinfo is None:
        raise ValueError(f"at must be a timezone-aware datetime, got {instant!r}")


@dataclass(frozen=True, slots=True)
class SplitBooked:
    """A split applied to a held position.

    Attributes
    ----------
    instrument_id : str
        What is held.
    ex_date : date
        First session the instrument trades in the new units.
    ratio : float
        New shares per old one: 2.0 for a 2-for-1, 0.125 for a 1-for-8 reverse
        split.
    quantity_before, quantity_after : float
        Units held on either side of it. The second may hold a fraction of a
        lot, until it is paid.
    at : datetime
        The execution instant it was booked at. Timezone-aware.

    Raises
    ------
    ValueError
        If the ratio or a quantity is not a finite positive number, or ``at``
        is naive.
    """

    instrument_id: str
    ex_date: date
    ratio: float
    quantity_before: float
    quantity_after: float
    at: datetime

    def __post_init__(self) -> None:
        """Reject a split that could not have happened."""
        require_identifier(self.instrument_id, "instrument_id")
        require_finite_positive(self.ratio, "ratio")
        require_finite_positive(self.quantity_before, "quantity_before")
        require_finite_positive(self.quantity_after, "quantity_after")
        _require_aware(self.at)


@dataclass(frozen=True, slots=True)
class FractionPaid:
    """The part of a lot a split left, paid in cash.

    Attributes
    ----------
    instrument_id : str
        What the fraction was of.
    quantity : float
        Units paid for, less than one lot.
    price : float
        The opening price they were paid at, per unit, in the instrument's
        currency.
    at : datetime
        The execution instant the cash was booked at. Timezone-aware.

    Raises
    ------
    ValueError
        If the quantity or the price is not a finite positive number, or
        ``at`` is naive.
    """

    instrument_id: str
    quantity: float
    price: float
    at: datetime

    def __post_init__(self) -> None:
        """Reject a payment that could not have happened."""
        require_identifier(self.instrument_id, "instrument_id")
        require_finite_positive(self.quantity, "quantity")
        require_finite_positive(self.price, "price")
        _require_aware(self.at)

    @property
    def cash(self) -> float:
        """Return what was paid into the cash account."""
        return self.quantity * self.price
