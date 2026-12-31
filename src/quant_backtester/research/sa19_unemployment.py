"""SA19: a trend filter that only acts while unemployment is rising.

The study ``research/SA19/trend_unemployment.md`` freezes: the US stock market
is left for Treasury bills over month *t+1* only if, at the end of month *t*,
its trend is down **and** unemployment is up. The trend and the switching book
are SA18's (:mod:`quant_backtester.research.sa18_trend`); this module adds what
is new: unemployment read as it was published, the two conditions put
together, and the exits of a book, with the best of them undone.

Availability. Market returns are ``RESTATED`` research series, labelled by the
month they describe. Unemployment is point in time: the decision at the end of
month *t* reads the ALFRED vintage in force on the last calendar day of *t*, up
to month *t-1*. Seven vintages of 1961 to 1963 already hold month *t*, published
in its last days: that rate is left unread, so that every decision has the same
lag. A vintage that stops short of *t-1* is refused; nothing is filled.

The functions are pure and perform no I/O; the scripts hand them the archived
text and the parsed returns.
"""

from __future__ import annotations

import calendar
import csv
import io
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from quant_backtester.data.sources.alfred import ALFRED_DATE_COLUMN, vintage_column
from quant_backtester.research.sa16_long_history import Reading
from quant_backtester.research.sa18_trend import SwitchMonth


def shifted(month: date, count: int) -> date:
    """Return the first day of the month ``count`` months after ``month``'s."""
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def vintage_day(month: date) -> date:
    """Return the last calendar day of ``month``: the vintage its decision reads."""
    return date(month.year, month.month, calendar.monthrange(month.year, month.month)[1])


def decision_months(first_holding: date, last_holding: date) -> list[date]:
    """Return the months whose ends decide the holding months, both included.

    The position held over a month is decided at the end of the month before.

    Raises
    ------
    ValueError
        If the first holding month is after the last.
    """
    if first_holding > last_holding:
        raise ValueError("the first holding month is after the last")
    months = [shifted(first_holding, -1)]
    while shifted(months[-1], 1) < last_holding:
        months.append(shifted(months[-1], 1))
    return months


def parse_vintages(text: str, series: str, vintages: Sequence[date]) -> dict[date, dict[date, int]]:
    """Return each vintage's observations, in tenths of a percent, by month.

    Parameters
    ----------
    text : str
        An ALFRED graph CSV: ``observation_date`` and one ``<series>_<vintage>``
        column per vintage.
    series : str
        The series id, ``"UNRATE"``.
    vintages : Sequence[date]
        The vintages the file must hold, no more and no fewer.

    Returns
    -------
    dict[date, dict[date, int]]
        Per vintage, the months it has a value for and the value. ``5.4``
        percent is ``54``: whole numbers, so that a tie with an average is
        exact. A month the vintage did not hold yet is absent.

    Raises
    ------
    ValueError
        If the columns are not the ones expected, a date is not the first day
        of a month or is out of order, or a value has more than one decimal.
    """
    rows = list(csv.reader(io.StringIO(text), strict=True))
    columns = [vintage_column(series, day) for day in vintages]
    if not rows or sorted(rows[0]) != sorted([ALFRED_DATE_COLUMN, *columns]):
        raise ValueError(f"the file does not hold exactly the {series} vintages asked for")
    header = rows[0]
    dates = header.index(ALFRED_DATE_COLUMN)
    result: dict[date, dict[date, int]] = {day: {} for day in vintages}
    places = [(day, header.index(column)) for day, column in zip(vintages, columns, strict=True)]
    previous: date | None = None
    for row in rows[1:]:
        if len(row) != len(header):
            raise ValueError(f"a row of {len(row)} cells under {len(header)} columns")
        month = date.fromisoformat(row[dates])
        if month.day != 1 or (previous is not None and month <= previous):
            raise ValueError(f"{month} is not a month start later than the row before it")
        previous = month
        for day, place in places:
            cell = row[place].strip()
            if cell not in ("", "."):
                result[day][month] = _tenths(cell)
    return result


def _tenths(cell: str) -> int:
    try:
        value = Decimal(cell) * 10
    except InvalidOperation as error:
        raise ValueError(f"not a rate: {cell!r}") from error
    if not value.is_finite() or value < 0 or value != value.to_integral_value():
        raise ValueError(f"not a rate with one decimal: {cell!r}")
    return int(value)


def known_rates(observations: Mapping[date, int], month: date, count: int) -> tuple[int, ...]:
    """Return the ``count`` rates up to the month before ``month``, oldest first.

    A rate of ``month`` itself, published before it ended, is left unread.

    Parameters
    ----------
    observations : Mapping[date, int]
        One vintage: the one in force at the end of ``month``.
    month : date
        The decision month *t*, as its first day.
    count : int
        Number of observations, the latest included.

    Raises
    ------
    ValueError
        If the vintage ends before month *t-1* or after month *t*, or one of
        the ``count`` months up to *t-1* is missing. A hole is refused, never
        filled.
    """
    if count < 1:
        raise ValueError("at least one observation is read")
    latest = max(observations, default=None)
    expected = shifted(month, -1)
    if latest is None or not expected <= latest <= month:
        raise ValueError(
            f"the vintage read at the end of {month:%Y-%m} ends at "
            f"{'nothing' if latest is None else f'{latest:%Y-%m}'}, not {expected:%Y-%m}"
        )
    wanted = [shifted(expected, -back) for back in range(count - 1, -1, -1)]
    missing = [day for day in wanted if day not in observations]
    if missing:
        raise ValueError(
            f"the vintage read at the end of {month:%Y-%m} has no value for {missing[0]:%Y-%m}"
        )
    return tuple(observations[day] for day in wanted)


def unemployment_up(rates: Sequence[int], window: int) -> bool:
    """Return whether the latest rate is strictly above the average of the last ``window``.

    Parameters
    ----------
    rates : Sequence[int]
        Rates in tenths of a percent, oldest first, the latest last.
    window : int
        Number of rates averaged, the latest included; at least two.

    Raises
    ------
    ValueError
        If the window is under two or there are fewer rates than it takes.
    """
    if window < 2:
        raise ValueError("the average takes at least two rates")
    if len(rates) < window:
        raise ValueError(f"{len(rates)} rates for an average of {window}")
    return rates[-1] * window > sum(rates[-window:])


def hold_market(trend_up: bool | None, rising: bool) -> bool:
    """Return whether the market is held: always, but when the trend is down and rates rise.

    Raises
    ------
    ValueError
        If the trend has no value yet.
    """
    if trend_up is None:
        raise ValueError("the trend has no value at this month end")
    return trend_up or not rising


@dataclass(frozen=True, slots=True)
class Exit:
    """One uninterrupted stay in bills.

    Attributes
    ----------
    first, last : date
        First and last months spent in bills, inclusive.
    relative : float
        What the stay brought against holding the market through it, net of
        its switches: the ratio of the two compounded values, less one.
    """

    first: date
    last: date
    relative: float


def exits(book: Sequence[SwitchMonth], market: Sequence[float], cost_rate: float) -> list[Exit]:
    """Return every stay in bills of a book, in order.

    Parameters
    ----------
    book : Sequence[SwitchMonth]
        The book's consecutive months.
    market : Sequence[float]
        The market's total return over the same months, as a fraction.
    cost_rate : float
        The cost of a switch the book was run at, as a fraction of the book.

    Returns
    -------
    list[Exit]
        The switch into bills is in the first month's net return. The switch
        back is charged to the stay although it is paid in the month after it;
        a stay the book ends or begins in has no such switch.
    """
    if len(book) != len(market):
        raise ValueError("the book and the market do not cover the same months")
    result: list[Exit] = []
    start: int | None = None
    for position in range(len(book) + 1):
        out = position < len(book) and not book[position].invested
        if out and start is None:
            start = position
        elif not out and start is not None:
            kept = math.prod(1.0 + record.net for record in book[start:position])
            if position < len(book):
                kept *= 1.0 - cost_rate
            passed = math.prod(1.0 + value for value in market[start:position])
            result.append(Exit(book[start].month, book[position - 1].month, kept / passed - 1.0))
            start = None
    return result


def without_best_exit(
    months: Sequence[date], signal: Sequence[bool | None], stays: Sequence[Exit]
) -> list[bool | None]:
    """Return the signal with the market held through the most profitable stay.

    Parameters
    ----------
    months : Sequence[date]
        The months the signal is aligned on.
    signal : Sequence[bool | None]
        Per month, what its end says to hold over the next one.
    stays : Sequence[Exit]
        The stays in bills the signal produced. The earliest wins a tie; with
        none, the signal comes back unchanged.
    """
    if len(months) != len(signal):
        raise ValueError("the signal does not cover the same months")
    if not stays:
        return list(signal)
    best = max(stays, key=lambda stay: stay.relative)
    return [
        True if best.first <= shifted(month, 1) <= best.last else value
        for month, value in zip(months, signal, strict=True)
    ]


def guarded_reading(plain: Reading, beats_without_best_exit: bool) -> Reading:
    """Cap a supported reading at ``UNCERTAIN`` when one exit carries it."""
    if plain is Reading.SUPPORTED_RETROSPECTIVE and not beats_without_best_exit:
        return Reading.UNCERTAIN
    return plain


def worse_reading(readings: Sequence[Reading]) -> Reading:
    """Return the least favourable of the readings: the hypothesis takes it."""
    order = (Reading.NOT_SUPPORTED, Reading.UNCERTAIN, Reading.SUPPORTED_RETROSPECTIVE)
    if not readings:
        raise ValueError("no reading to compare")
    return min(readings, key=order.index)
