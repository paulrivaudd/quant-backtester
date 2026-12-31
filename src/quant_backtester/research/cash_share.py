"""A fixed money-market share beside equities: what it costs and what it spares.

The arithmetic of the study ``research/cash_share/cash_share.md`` freezes: a
book held at constant weights of the US market and the one-month Treasury bill
month by month, the measures of an equity curve in excess of the money market,
and the frozen reading. The funds' books are run by the project's engine, not
here.

Every monthly input is ``RESTATED`` and labelled by the month it describes. The
weights are constants, so no decision reads any data beyond the weights the
book holds at the end of the month before. The functions are pure and perform
no I/O.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

import pandas as pd

from quant_backtester.analytics.performance import max_drawdown
from quant_backtester.research.sa16_long_history import Reading


@dataclass(frozen=True, slots=True)
class MixBook:
    """A constant mix of the market and the bill, held over consecutive months.

    Attributes
    ----------
    net, gross : tuple[float, ...]
        Return of each month after and before the cost of its trade.
    trades : int
        Months before which the book was brought back to its target.
    """

    net: tuple[float, ...]
    gross: tuple[float, ...]
    trades: int


def run_mix(
    market: Sequence[float], bills: Sequence[float], share: float, band: float, cost_rate: float
) -> MixBook:
    """Hold ``share`` in bills and the rest in the market, back to target at the band.

    Parameters
    ----------
    market, bills : Sequence[float]
        Monthly total returns of the two assets, as fractions, on the same months.
    share : float
        Target weight of the bills, in ``[0, 1)``.
    band : float
        The book is traded at a month end when a weight is this far from its
        target or further, as in the engine's rebalancing rule.
    cost_rate : float
        One-way cost, as a fraction of traded value. A trade of ``g`` in weight
        sells ``g`` and buys ``g``. The first purchase is free.

    Returns
    -------
    MixBook
        One net and one gross return per month.

    Raises
    ------
    ValueError
        If the series differ in length or are empty, or a parameter is out of
        its range.
    """
    if len(market) != len(bills) or not market:
        raise ValueError("the market and the bill cover the same months, at least one")
    if not 0.0 <= share < 1.0:
        raise ValueError(f"the money-market share lies in [0, 1), got {share!r}")
    if not 0.0 < band < 1.0 or not 0.0 <= cost_rate < 1.0:
        raise ValueError("the band and the cost rate are fractions")
    held, trades = share, 0
    net, gross = [], []
    for equity_return, bill_return in zip(market, bills, strict=True):
        gap = abs(held - share)
        cost = 0.0
        if gap >= band:
            cost, held, trades = 2.0 * gap * cost_rate, share, trades + 1
        value = (1.0 - held) * equity_return + held * bill_return
        gross.append(value)
        net.append((1.0 - cost) * (1.0 + value) - 1.0 if cost else value)
        held = held * (1.0 + bill_return) / (1.0 + value)
    return MixBook(tuple(net), tuple(gross), trades)


def monthly_curve(months: Sequence[date], returns: Sequence[float]) -> pd.Series:  # type: ignore[type-arg]
    """Return the value of one unit at each month end, labelled by the month's first day.

    A first point of 1 is labelled by the month before the first one held, so
    that a fall starting on the first month is measured from the start.
    """
    first = months[0]
    before = date(first.year - (first.month == 1), (first.month - 2) % 12 + 1, 1)
    values = [1.0]
    for value in returns:
        values.append(values[-1] * (1.0 + value))
    return pd.Series(values, index=[before, *months])


def scaled_drawdown(drawdown: float, share: float) -> float:
    """Return the maximum drawdown a share of money market is expected to leave.

    Parameters
    ----------
    drawdown : float
        Maximum drawdown without money market, as a negative fraction.
    share : float
        The money-market share.

    Returns
    -------
    float
        ``(1 - D)^(1 - c) - 1``, a negative fraction: the fall of a book holding
        ``1 - c`` of the asset in logarithm, the money market earning nothing.
    """
    if not -1.0 < drawdown <= 0.0 or not 0.0 <= share < 1.0:
        raise ValueError("a drawdown lies in (-1, 0] and a share in [0, 1)")
    return float((1.0 + drawdown) ** (1.0 - share) - 1.0)


def curve_measures(
    curve: pd.Series,  # type: ignore[type-arg]
    money: pd.Series,  # type: ignore[type-arg]
    periods_per_year: int,
    years: float,
) -> dict[str, float | str | None]:
    """Return the measures of a curve, its Sharpe ratio in excess of the money market.

    Parameters
    ----------
    curve, money : pd.Series
        Values of the book and of the money market held alone, on the same dates.
    periods_per_year : int
        Points in a year: 252 sessions or 12 months.
    years : float
        Length of the curve in years, for the compound annual return.

    Returns
    -------
    dict[str, float | str | None]
        ``cagr``, ``volatility``, ``sharpe`` (``None`` for a constant excess
        return), ``max_drawdown`` with its ISO dates of peak, trough and
        recovery (``None`` when not recovered), ``worst_year`` over
        ``periods_per_year`` consecutive points (``None`` when shorter),
        ``worst_calendar_year`` over complete calendar years, and ``growth``.
    """
    if not curve.index.equals(money.index) or len(curve) < 3 or years <= 0.0:
        raise ValueError("the book and the money market share their dates, at least three")
    values = [float(value) for value in curve.to_numpy()]
    cash = [float(value) for value in money.to_numpy()]
    returns = [after / before - 1.0 for before, after in pairwise(values)]
    excess = [
        value - (after / before - 1.0)
        for value, (before, after) in zip(returns, pairwise(cash), strict=True)
    ]
    spread = _deviation(excess)
    fall = max_drawdown(curve)
    rolling = [
        end / start - 1.0 for start, end in zip(values, values[periods_per_year:], strict=False)
    ]
    calendar = _calendar_years(curve)
    growth = values[-1] / values[0]

    def iso(day: date | None) -> str | None:
        return None if day is None else day.isoformat()

    return {
        "cagr": growth ** (1.0 / years) - 1.0,
        "volatility": _deviation(returns) * math.sqrt(periods_per_year),
        "sharpe": None
        if spread < 1e-12
        else math.fsum(excess) / len(excess) / spread * math.sqrt(periods_per_year),
        "max_drawdown": fall.depth,
        "peak": iso(fall.peak_date),
        "trough": iso(fall.trough_date),
        "recovery": iso(fall.recovery_date),
        "worst_year": min(rolling) if rolling else None,
        "worst_calendar_year": min(calendar.values()) if calendar else None,
        "growth": growth,
    }


def rolling_costs(
    reference: Sequence[float], book: Sequence[float], months: int, periods_per_year: int
) -> list[float]:
    """Return the annual return given up against the reference over every rolling window.

    Parameters
    ----------
    reference, book : Sequence[float]
        Monthly net returns of the book without and with money market.
    months : int
        Length of a window; one starts every month.
    periods_per_year : int
        Months in a year.

    Returns
    -------
    list[float]
        Reference CAGR less the book's, positive when the share cost something.
    """
    if len(reference) != len(book) or not 0 < months <= len(book):
        raise ValueError("the two books cover the same months, at least one window long")

    def cagr(returns: Sequence[float]) -> float:
        logs = math.fsum(math.log1p(value) for value in returns)
        return math.expm1(logs * periods_per_year / months)

    return [
        cagr(reference[start : start + months]) - cagr(book[start : start + months])
        for start in range(len(book) - months + 1)
    ]


def holds(
    table: Mapping[float, Mapping[str, float | str | None]],
    drawdown_tolerance: float,
    sharpe_tolerance: float,
) -> bool:
    """Return whether every share only scaled the risk down, by the frozen tolerances.

    Parameters
    ----------
    table : Mapping[float, Mapping[str, float | str | None]]
        By share, the measures of :func:`curve_measures`; ``0.0`` is the reference.
    drawdown_tolerance, sharpe_tolerance : float
        Largest gap allowed to :func:`scaled_drawdown` and to the reference's Sharpe.
    """
    base_fall, base_sharpe = _number(table[0.0], "max_drawdown"), _number(table[0.0], "sharpe")
    return all(
        abs(_number(row, "max_drawdown") - scaled_drawdown(base_fall, share)) <= drawdown_tolerance
        and abs(_number(row, "sharpe") - base_sharpe) <= sharpe_tolerance
        for share, row in table.items()
    )


def cash_share_reading(holds_declared: bool, holds_stressed: bool) -> Reading:
    """Apply the frozen reading to one series, from declared and doubled costs."""
    if not holds_declared:
        return Reading.NOT_SUPPORTED
    return Reading.SUPPORTED_RETROSPECTIVE if holds_stressed else Reading.UNCERTAIN


def _number(row: Mapping[str, float | str | None], key: str) -> float:
    value = row[key]
    if not isinstance(value, float):
        raise ValueError(f"the reading needs a number for {key}")
    return value


def _deviation(values: Sequence[float]) -> float:
    mean = math.fsum(values) / len(values)
    return math.sqrt(math.fsum((value - mean) ** 2 for value in values) / (len(values) - 1))


def _calendar_years(curve: pd.Series) -> dict[int, float]:  # type: ignore[type-arg]
    """Return the return of each calendar year whose every month has a point."""
    last: dict[tuple[int, int], float] = {}
    for day, value in zip(curve.index, curve.to_numpy(), strict=True):
        if not isinstance(day, date):
            raise ValueError("a curve is indexed by dates")
        last[(day.year, day.month)] = float(value)
    return {
        year: last[(year, 12)] / last[(year - 1, 12)] - 1.0
        for year in sorted({key[0] for key in last})
        if (year - 1, 12) in last and all((year, month) in last for month in range(1, 13))
    }
