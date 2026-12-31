"""Tests of the money-market share's arithmetic: the mix, the measures, the reading."""

from __future__ import annotations

import math
import random
from datetime import date

import pandas as pd
import pytest

from quant_backtester.research.cash_share import (
    cash_share_reading,
    curve_measures,
    holds,
    monthly_curve,
    rolling_costs,
    run_mix,
    scaled_drawdown,
)
from quant_backtester.research.sa16_long_history import Reading


def consecutive_months(count: int, first: date = date(2000, 1, 1)) -> list[date]:
    start = first.year * 12 + first.month - 1
    return [date(number // 12, number % 12 + 1, 1) for number in range(start, start + count)]


def test_the_mix_by_hand() -> None:
    # 20% bills. The market doubles: 0.8 * 1 = +80%, the bills fall to 0.2 / 1.8
    # of the book, 8.9 points from target. Back to 20% before month two, at
    # 2 * 0.0889 * 0.001 of the book; then the market loses half: -40%.
    book = run_mix([1.0, -0.5], [0.0, 0.0], 0.20, band=0.03, cost_rate=0.001)
    gap = 0.20 - 0.2 / 1.8
    assert book.gross == pytest.approx((0.80, -0.40))
    assert book.net == pytest.approx((0.80, (1.0 - 2.0 * gap * 0.001) * 0.60 - 1.0))
    assert book.trades == 1


def test_inside_the_band_the_book_drifts_and_pays_nothing() -> None:
    book = run_mix([0.05, 0.05], [0.0, 0.0], 0.20, band=0.03, cost_rate=0.5)
    held = 0.2 / 1.04
    assert book.trades == 0 and book.net == book.gross
    assert book.net[1] == pytest.approx((1.0 - held) * 0.05)


def test_no_share_is_the_market_and_pays_nothing() -> None:
    market = [0.10, -0.30, 0.02]
    book = run_mix(market, [0.01] * 3, 0.0, band=0.03, cost_rate=0.01)
    assert book.net == pytest.approx(market) and book.trades == 0


def test_a_later_month_does_not_change_an_earlier_one() -> None:
    generator = random.Random(1)
    market = [generator.gauss(0.01, 0.08) for _ in range(60)]
    bills = [0.003] * 60
    whole = run_mix(market, bills, 0.30, 0.03, 0.001)
    altered = run_mix([*market[:40], 9.0, *market[41:]], bills, 0.30, 0.03, 0.001)
    assert whole.net[:40] == altered.net[:40] and whole.net[40] != altered.net[40]


@pytest.mark.parametrize(
    ("market", "bills", "share", "band", "cost"),
    [
        ([], [], 0.1, 0.03, 0.0),
        ([0.1], [0.1, 0.1], 0.1, 0.03, 0.0),
        ([0.1], [0.1], 1.0, 0.03, 0.0),
        ([0.1], [0.1], -0.1, 0.03, 0.0),
        ([0.1], [0.1], 0.1, 0.0, 0.0),
        ([0.1], [0.1], 0.1, 0.03, -0.1),
    ],
)
def test_a_mix_that_cannot_be_held_is_refused(
    market: list[float], bills: list[float], share: float, band: float, cost: float
) -> None:
    with pytest.raises(ValueError):
        run_mix(market, bills, share, band, cost)


def test_the_curve_starts_at_one_the_month_before() -> None:
    curve = monthly_curve([date(2000, 1, 1), date(2000, 2, 1)], [0.10, -0.50])
    assert list(curve.index) == [date(1999, 12, 1), date(2000, 1, 1), date(2000, 2, 1)]
    assert curve.to_list() == pytest.approx([1.0, 1.10, 0.55])


def test_the_formula_is_the_fall_of_the_equity_part_in_logarithm() -> None:
    assert scaled_drawdown(-0.50, 0.0) == pytest.approx(-0.50)
    assert scaled_drawdown(-0.50, 0.30) == pytest.approx(0.5**0.7 - 1.0)
    assert scaled_drawdown(0.0, 0.30) == 0.0
    with pytest.raises(ValueError):
        scaled_drawdown(-1.0, 0.30)


def test_the_measures_by_hand() -> None:
    returns = [0.10] + [0.0] * 11 + [-0.20] + [0.0] * 11 + [0.50] + [0.0] * 11
    months = consecutive_months(36)
    curve, money = monthly_curve(months, returns), monthly_curve(months, [0.01] * 36)
    row = curve_measures(curve, money, 12, 3.0)
    assert row["growth"] == pytest.approx(1.1 * 0.8 * 1.5)
    assert row["cagr"] == pytest.approx(1.32 ** (1 / 3) - 1.0)
    assert row["max_drawdown"] == pytest.approx(-0.20)
    assert (row["peak"], row["trough"], row["recovery"]) == (
        "2000-01-01",
        "2001-01-01",
        "2002-01-01",
    )
    assert row["worst_calendar_year"] == pytest.approx(-0.20)
    assert row["worst_year"] == pytest.approx(-0.20)
    mean = sum(returns) / 36
    spread = math.sqrt(sum((value - mean) ** 2 for value in returns) / 35)
    assert row["sharpe"] == pytest.approx((mean - 0.01) / spread * math.sqrt(12))
    assert row["volatility"] == pytest.approx(spread * math.sqrt(12))


def test_a_short_curve_has_no_worst_year_and_an_open_fall_no_recovery() -> None:
    months = consecutive_months(3)
    curve = monthly_curve(months, [0.1, -0.2, 0.0])
    row = curve_measures(curve, monthly_curve(months, [0.0] * 3), 12, 0.25)
    assert row["worst_year"] is None and row["worst_calendar_year"] is None
    assert row["recovery"] is None
    alone = curve_measures(curve, curve, 12, 0.25)
    assert alone["sharpe"] is None


def test_measures_need_shared_dates() -> None:
    curve = monthly_curve(consecutive_months(4), [0.0, 0.1, 0.0, 0.1])
    with pytest.raises(ValueError, match="share their dates"):
        curve_measures(curve, curve.iloc[1:], 12, 1.0)
    with pytest.raises(ValueError, match="share their dates"):
        curve_measures(pd.Series([1.0], [date(2000, 1, 1)]), curve.iloc[:1], 12, 1.0)


def test_the_return_given_up_over_every_window() -> None:
    costs = rolling_costs([0.10, 0.10, -0.50], [0.05, 0.05, 0.0], 1, 1)
    assert costs == pytest.approx([0.05, 0.05, -0.50])
    assert len(rolling_costs([0.0] * 24, [0.0] * 24, 12, 12)) == 13
    with pytest.raises(ValueError):
        rolling_costs([0.0] * 3, [0.0] * 3, 4, 12)


def test_the_reading_holds_only_when_every_share_is_within_tolerance() -> None:
    def table(fall: float, sharpe: float) -> dict[float, dict[str, float | str | None]]:
        return {
            0.0: {"max_drawdown": -0.50, "sharpe": 0.40},
            0.30: {"max_drawdown": fall, "sharpe": sharpe},
        }

    expected = scaled_drawdown(-0.50, 0.30)
    assert holds(table(expected + 0.029, 0.44), 0.03, 0.05)
    assert not holds(table(expected - 0.031, 0.40), 0.03, 0.05)
    assert not holds(table(expected, 0.46), 0.03, 0.05)
    with pytest.raises(ValueError, match="max_drawdown"):
        holds({0.0: {"max_drawdown": None, "sharpe": 0.4}}, 0.03, 0.05)


def test_the_three_readings() -> None:
    assert cash_share_reading(False, True) is Reading.NOT_SUPPORTED
    assert cash_share_reading(True, False) is Reading.UNCERTAIN
    assert cash_share_reading(True, True) is Reading.SUPPORTED_RETROSPECTIVE
