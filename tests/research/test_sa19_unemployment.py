"""Tests of SA19's rule: the vintages, the two conditions, the exits and the guard."""

from __future__ import annotations

from datetime import date

import pytest

from quant_backtester.research.sa16_long_history import Reading
from quant_backtester.research.sa18_trend import run_switch_book
from quant_backtester.research.sa19_unemployment import (
    Exit,
    decision_months,
    exits,
    guarded_reading,
    hold_market,
    known_rates,
    parse_vintages,
    shifted,
    unemployment_up,
    vintage_day,
    without_best_exit,
    worse_reading,
)


def months(count: int, year: int = 2000) -> list[date]:
    return [date(year + index // 12, index % 12 + 1, 1) for index in range(count)]


def test_months_shift_across_years_and_a_vintage_is_the_last_day_of_its_month() -> None:
    assert shifted(date(2000, 1, 1), -1) == date(1999, 12, 1)
    assert shifted(date(1999, 12, 1), 14) == date(2001, 2, 1)
    assert vintage_day(date(2000, 2, 1)) == date(2000, 2, 29)
    assert vintage_day(date(1961, 3, 1)) == date(1961, 3, 31)


def test_a_holding_month_is_decided_at_the_end_of_the_month_before() -> None:
    decided = decision_months(date(1961, 4, 1), date(1961, 6, 1))
    assert decided == [date(1961, 3, 1), date(1961, 4, 1), date(1961, 5, 1)]
    assert decision_months(date(1961, 4, 1), date(1961, 4, 1)) == [date(1961, 3, 1)]
    assert len(decision_months(date(1961, 4, 1), date(2018, 7, 1))) == 688
    with pytest.raises(ValueError, match="after the last"):
        decision_months(date(1961, 5, 1), date(1961, 4, 1))


FIRST, SECOND = date(1961, 3, 31), date(1961, 4, 30)
HEADER = "observation_date,UNRATE_19610331,UNRATE_19610430\n"


def test_each_vintage_keeps_only_what_it_held() -> None:
    text = HEADER + "1961-01-01,6.6,6.7\n1961-02-01,6.8,6.9\n1961-03-01,,6.9\n1961-04-01,.,\n"
    assert parse_vintages(text, "UNRATE", [FIRST, SECOND]) == {
        FIRST: {date(1961, 1, 1): 66, date(1961, 2, 1): 68},
        SECOND: {date(1961, 1, 1): 67, date(1961, 2, 1): 69, date(1961, 3, 1): 69},
    }


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "exactly the UNRATE vintages"),
        ("observation_date,UNRATE_19610331\n1961-01-01,6.6\n", "exactly the UNRATE vintages"),
        (HEADER + "1961-01-02,6.6,6.6\n", "not a month start"),
        (HEADER + "1961-02-01,6.6,6.6\n1961-01-01,6.6,6.6\n", "later than the row before"),
        (HEADER + "1961-01-01,6.65,6.6\n", "one decimal"),
        (HEADER + "1961-01-01,NaN,6.6\n", "one decimal"),
        (HEADER + "1961-01-01,high,6.6\n", "not a rate"),
        (HEADER + "1961-01-01,6.6\n", "a row of 2 cells"),
    ],
)
def test_a_file_that_is_not_the_vintages_asked_for_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_vintages(text, "UNRATE", [FIRST, SECOND])


def test_a_decision_reads_the_months_up_to_the_one_before_it() -> None:
    observations = {month: 50 + index for index, month in enumerate(months(4))}
    assert known_rates(observations, date(2000, 5, 1), 3) == (51, 52, 53)
    # Published before the month ended, as in 1961: left unread, the same lag.
    assert known_rates(observations, date(2000, 4, 1), 3) == (50, 51, 52)
    # Two months ahead is a later vintage than the decision's.
    with pytest.raises(ValueError, match="ends at 2000-04, not 2000-02"):
        known_rates(observations, date(2000, 3, 1), 1)
    with pytest.raises(ValueError, match="ends at 2000-04, not 2000-05"):
        known_rates(observations, date(2000, 6, 1), 3)
    with pytest.raises(ValueError, match="ends at nothing"):
        known_rates({}, date(2000, 5, 1), 3)


def test_a_hole_in_the_average_is_refused_not_filled() -> None:
    observations = {month: 50 for month in months(4) if month.month != 2}
    with pytest.raises(ValueError, match="no value for 2000-02"):
        known_rates(observations, date(2000, 5, 1), 3)
    assert known_rates(observations, date(2000, 5, 1), 2) == (50, 50)


def test_unemployment_is_up_strictly_above_its_average_and_a_tie_is_a_tie() -> None:
    # The average of three includes the latest: (50 + 50 + 53) / 3 = 51 < 53.
    assert unemployment_up([50, 50, 53], 3)
    assert not unemployment_up([53, 50, 50], 3)
    # In binary floats the average of twelve 5.4 is not always 5.4.
    assert not unemployment_up([54] * 12, 12)
    # Only the last `window` rates are averaged.
    assert unemployment_up([99, 50, 51], 2)
    with pytest.raises(ValueError, match="2 rates for an average of 3"):
        unemployment_up([50, 51], 3)
    with pytest.raises(ValueError, match="at least two"):
        unemployment_up([50], 1)


def test_the_market_is_left_only_when_both_conditions_hold() -> None:
    assert hold_market(True, True) and hold_market(True, False) and hold_market(False, False)
    assert not hold_market(False, True)
    with pytest.raises(ValueError, match="no value"):
        hold_market(None, True)


MARKET = [0.0, 0.10, -0.20, -0.10, 0.10, 0.30, -0.50]
BILLS = [0.01] * 7
# Held: Feb in, Mar and Apr out, May in, Jun out, Jul in.
SIGNAL: list[bool | None] = [True, False, False, True, False, True, None]
SPAN = (date(2000, 2, 1), date(2000, 7, 1))


def test_an_exit_is_measured_against_the_market_net_of_both_switches() -> None:
    book = run_switch_book(months(7), MARKET, BILLS, SIGNAL, *SPAN, 0.002)
    stays = exits(book, MARKET[1:], 0.002)
    assert [(stay.first.month, stay.last.month) for stay in stays] == [(3, 4), (6, 6)]
    assert stays[0].relative == pytest.approx(0.998**2 * 1.01**2 / (0.8 * 0.9) - 1)
    assert stays[1].relative == pytest.approx(0.998**2 * 1.01 / 1.3 - 1)
    # The stays account for the whole gap between the book and the market.
    gap = wealth = 1.0
    for stay in stays:
        gap *= 1 + stay.relative
    for record, value in zip(book, MARKET[1:], strict=True):
        wealth *= (1 + record.net) / (1 + value)
    assert wealth == pytest.approx(gap)


def test_an_exit_at_either_end_of_the_book_pays_one_switch() -> None:
    book = run_switch_book(months(4), MARKET[:4], BILLS[:4], [False, True, False, None],
                           date(2000, 2, 1), date(2000, 4, 1), 0.002)  # fmt: skip
    opening, closing = exits(book, MARKET[1:4], 0.002)
    assert opening.relative == pytest.approx(0.998 * 1.01 / 1.10 - 1)
    assert closing.relative == pytest.approx(0.998 * 1.01 / 0.90 - 1)
    assert exits([], [], 0.002) == []
    with pytest.raises(ValueError, match="same months"):
        exits(book, MARKET, 0.002)


def test_undoing_the_best_exit_holds_the_market_through_it_and_pays_nothing() -> None:
    book = run_switch_book(months(7), MARKET, BILLS, SIGNAL, *SPAN, 0.002)
    altered = without_best_exit(months(7), SIGNAL, exits(book, MARKET[1:], 0.002))
    assert altered == [True, True, True, True, False, True, None]
    undone = run_switch_book(months(7), MARKET, BILLS, altered, *SPAN, 0.002)
    assert [record.invested for record in undone] == [True, True, True, True, False, True]
    assert [record.net for record in undone][:4] == MARKET[1:5]
    assert without_best_exit(months(7), SIGNAL, []) == SIGNAL
    tie = [Exit(date(2000, 3, 1), date(2000, 4, 1), 0.1), Exit(SPAN[1], SPAN[1], 0.1)]
    assert without_best_exit(months(7), SIGNAL, tie) == altered
    with pytest.raises(ValueError, match="same months"):
        without_best_exit(months(3), SIGNAL, [])


def test_one_exit_cannot_carry_a_supported_reading() -> None:
    supported, uncertain, refused = (
        Reading.SUPPORTED_RETROSPECTIVE,
        Reading.UNCERTAIN,
        Reading.NOT_SUPPORTED,
    )
    assert guarded_reading(supported, True) is supported
    assert guarded_reading(supported, False) is uncertain
    assert guarded_reading(uncertain, False) is uncertain
    assert guarded_reading(refused, False) is refused
    assert worse_reading([supported, uncertain]) is uncertain
    assert worse_reading([refused, supported]) is refused
    assert worse_reading([supported, supported]) is supported
    with pytest.raises(ValueError, match="no reading"):
        worse_reading([])
