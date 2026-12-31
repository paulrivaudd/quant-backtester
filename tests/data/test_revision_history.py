"""What two readings of one history say, on a handful of sessions anyone can check."""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest

from quant_backtester.data.calendars import CalendarRegistry
from quant_backtester.data.instruments import AssetType, DataType, Instrument
from quant_backtester.data.normalizer import YahooNormalizer
from quant_backtester.data.revision_history import (
    ActionReading,
    BarReading,
    Change,
    ChangeKind,
    compare_actions,
    compare_bars,
    read_actions,
    read_bars,
)
from quant_backtester.data.sources.base import RawDownload

DAYS = [date(2026, 9, day) for day in (7, 8, 9, 10, 11, 14, 15, 16, 17, 18)]
"""Two weeks of sessions, no holiday among them."""

FIRST = datetime(2026, 9, 18, 20, 0, tzinfo=UTC)
LATER = FIRST + timedelta(days=40)

FUND = Instrument(
    id="FUND",
    name="A fund",
    asset_type=AssetType.ETF,
    data_type=DataType.BAR,
    currency="EUR",
    primary_source="YAHOO",
    source_symbol="FUND.PA",
    tradable=False,
    calendar_id="XPAR",
)


def bars(days: list[date], **closes: float) -> pd.DataFrame:
    """Return flat bars at 100, except the closes given as ``d0907=101.0``."""
    return pd.DataFrame(
        [
            {
                "instrument_id": "FUND",
                "session_date": day,
                "open": 100.0,
                "high": 110.0,
                "low": 90.0,
                "close": closes.get(f"d{day:%m%d}", 100.0),
                "volume": 1_000.0,
                "open_available_at_utc": datetime(day.year, day.month, day.day, 7, tzinfo=UTC),
                "close_available_at_utc": datetime(
                    day.year, day.month, day.day, 15, 30, tzinfo=UTC
                ),
                "source": "YAHOO",
                "source_fetch_id": "F",
            }
            for day in days
        ]
    )


def reading(at: datetime, days: list[date], served: pd.DataFrame | None = None) -> BarReading:
    """Return an answer to a request for ``days``, flat unless told otherwise."""
    return BarReading(at, days[0], days[-1], bars(days) if served is None else served)


def test_no_reading_and_one_reading_say_that_nothing_was_read_again() -> None:
    assert compare_bars([], 5).sessions == 0
    alone = compare_bars([reading(FIRST, DAYS)], 5)
    assert (alone.sessions, alone.read_again, alone.read_again_later) == (10, 0, 0)
    assert alone.changes == ()


def test_the_share_read_again_counts_sessions_and_the_time_between_readings() -> None:
    history = compare_bars(
        [
            reading(FIRST, DAYS),
            reading(FIRST + timedelta(days=1), DAYS[-4:]),
            reading(LATER, DAYS[-2:]),
        ],
        5,
    )
    assert (history.readings, history.sessions) == (3, 10)
    assert history.read_again == 4
    assert history.read_again_later == 2
    assert history.changes == ()


def test_a_value_that_moved_is_reported_once_with_the_readings_around_it() -> None:
    moved = bars(DAYS, d0907=101.0)
    last = LATER + timedelta(days=1)
    history = compare_bars(
        [reading(last, DAYS, moved), reading(FIRST, DAYS), reading(LATER, DAYS, moved)], 5
    )
    assert history.changes == (
        Change(ChangeKind.VALUE, DAYS[0], "close", 100.0, 101.0, FIRST, LATER, False),
    )
    assert history.changes[0].relative == pytest.approx(0.01)
    assert not history.changes[0].is_rounding


def test_an_update_reaches_the_overlap_before_the_last_session_held_and_no_further() -> None:
    """Ten sessions held: an update asks again from the fifth, as the updater does."""
    moved = bars(DAYS, d0910=101.0, d0911=101.0)
    history = compare_bars([reading(FIRST, DAYS), reading(LATER, DAYS, moved)], 5)
    assert [(change.day, change.within_update_reach) for change in history.changes] == [
        (DAYS[3], False),
        (DAYS[4], True),
    ]


def test_a_float32_neighbour_is_rounding_and_a_value_that_vanished_is_not() -> None:
    again = bars(DAYS, d0907=100.0 * (1 + 1.2e-7), d0908=math.nan)
    rounding, vanished = compare_bars(
        [reading(FIRST, DAYS), reading(LATER, DAYS, again)], 5
    ).changes
    assert rounding.is_rounding
    assert not vanished.is_rounding
    assert math.isnan(vanished.relative)


def test_a_session_withdrawn_then_served_again_is_two_changes() -> None:
    holed = bars([day for day in DAYS if day != DAYS[1]])
    last = LATER + timedelta(days=1)
    history = compare_bars(
        [reading(FIRST, DAYS), reading(LATER, DAYS, holed), reading(last, DAYS)], 5
    )
    assert [(change.kind, change.day, change.read_at) for change in history.changes] == [
        (ChangeKind.WITHDRAWN, DAYS[1], LATER),
        (ChangeKind.ADDED, DAYS[1], last),
    ]


def test_a_session_an_earlier_answer_should_have_held_is_added_late() -> None:
    holed = bars([day for day in DAYS if day != DAYS[1]])
    history = compare_bars([reading(FIRST, DAYS, holed), reading(LATER, DAYS)], 5)
    assert [(change.kind, change.day) for change in history.changes] == [
        (ChangeKind.ADDED, DAYS[1])
    ]


def test_new_sessions_a_shorter_range_and_an_unfinished_session_are_not_changes() -> None:
    noon = datetime(2026, 9, 18, 10, 0, tzinfo=UTC)
    before_the_close = BarReading(noon, DAYS[0], DAYS[-1], bars(DAYS[:-1]), frozenset({DAYS[-1]}))
    unserved = BarReading(noon, DAYS[0], DAYS[-1], bars(DAYS[:-1]))
    for first in (before_the_close, unserved):
        assert compare_bars([first, reading(LATER, DAYS)], 5).changes == ()
    # Served and dropped, on a session already held: not a withdrawal either.
    again = BarReading(LATER, DAYS[0], DAYS[-1], bars(DAYS[:-1]), frozenset({DAYS[-1]}))
    assert compare_bars([reading(FIRST, DAYS), again], 5).changes == ()


def test_a_later_reading_does_not_change_what_the_earlier_ones_say() -> None:
    earlier = [reading(FIRST, DAYS), reading(LATER, DAYS, bars(DAYS, d0907=101.0))]
    future = reading(LATER + timedelta(days=1), DAYS, bars(DAYS, d0907=999.0))
    known = compare_bars(earlier, 5).changes
    assert compare_bars([*earlier, future], 5).changes[: len(known)] == known


# -- from what Yahoo sends ------------------------------------------------


def yahoo_frame(columns: dict[str, list[float]], days: list[date]) -> pd.DataFrame:
    index = pd.DatetimeIndex([pd.Timestamp(day) for day in days]).tz_localize("Europe/Paris")
    return pd.DataFrame(columns, index=index)


def prices(scale: float, days: list[date]) -> pd.DataFrame:
    """Return flat raw bars, prices divided by ``scale`` and volumes multiplied by it."""
    count = len(days)
    return yahoo_frame(
        {
            "Open": [100.0 / scale] * count,
            "High": [110.0 / scale] * count,
            "Low": [90.0 / scale] * count,
            "Close": [100.0 / scale] * count,
            "Volume": [1_000.0 * scale] * count,
        },
        days,
    )


def download(frame: pd.DataFrame, at: datetime, **request: object) -> RawDownload:
    return RawDownload("FUND", "YAHOO", f"{at:%Y%m%dT%H%M%SZ}", at, frame, request)


def test_a_split_restates_the_whole_history_and_revises_none_of_it(
    calendars: CalendarRegistry,
) -> None:
    asked = {"start": DAYS[0].isoformat(), "end_inclusive": DAYS[-1].isoformat()}
    split = {
        "ex_date": "2026-10-01",
        "ratio": 4.0,
        "close_before": 25.0,
        "close_after": 25.1,
    }
    answers = [
        download(prices(1.0, DAYS), FIRST, **asked),
        download(prices(4.0, DAYS), LATER, splits=[split], **asked),
    ]
    readings = [
        read_bars(FUND, answer, calendars.get("XPAR"), YahooNormalizer()) for answer in answers
    ]
    history = compare_bars([entry for entry in readings if entry is not None], 5)
    assert history.read_again_later == 10
    assert history.changes == ()


def test_an_answer_without_its_range_covers_what_it_served(calendars: CalendarRegistry) -> None:
    calendar, normalizer = calendars.get("XPAR"), YahooNormalizer()
    served = read_bars(FUND, download(prices(1.0, DAYS), FIRST), calendar, normalizer)
    assert served is not None
    assert (served.start, served.end) == (DAYS[0], DAYS[-1])
    assert read_bars(FUND, download(prices(1.0, []), FIRST), calendar, normalizer) is None


def actions(at: datetime, rows: dict[date, tuple[float, float]]) -> RawDownload:
    """Return a raw actions answer: ``{ex_date: (dividend, split)}``."""
    return download(
        yahoo_frame(
            {
                "Dividends": [dividend for dividend, _ in rows.values()],
                "Stock Splits": [ratio for _, ratio in rows.values()],
            },
            list(rows),
        ),
        at,
        endpoint="actions",
        # An update asks for a few days; Yahoo ignores it and serves everything.
        start=DAYS[-1].isoformat(),
        end_inclusive=DAYS[-1].isoformat(),
    )


def test_an_action_is_compared_over_the_whole_history(calendars: CalendarRegistry) -> None:
    before = actions(FIRST, {DAYS[0]: (1.0, 0.0), DAYS[2]: (2.0, 0.0)})
    after = actions(
        LATER,
        {
            DAYS[0]: (1.5, 0.0),  # amount corrected
            # DAYS[2] withdrawn
            DAYS[3]: (0.5, 0.0),  # reported late
            date(2026, 10, 1): (0.7, 0.0),  # new since: not a change
        },
    )
    readings: list[ActionReading] = [
        read_actions(FUND, answer, calendars.get("XPAR"), YahooNormalizer(), DAYS[0])
        for answer in (after, before)
    ]
    found = compare_actions(readings, [reading(FIRST, DAYS)], 5)
    assert [(change.kind, change.day, change.old, change.new) for change in found[:1]] == [
        (ChangeKind.VALUE, DAYS[0], 1.0, 1.5)
    ]
    assert [(change.kind, change.day) for change in found[1:]] == [
        (ChangeKind.WITHDRAWN, DAYS[2]),
        (ChangeKind.ADDED, DAYS[3]),
    ]
    assert {change.field for change in found} == {"DIVIDEND"}


def test_a_late_action_older_than_the_range_of_an_update_is_out_of_its_reach(
    calendars: CalendarRegistry,
) -> None:
    """Ten sessions held: an update asks from the fifth, and drops older actions."""
    late = {DAYS[3]: (0.5, 0.0), DAYS[4]: (0.6, 0.0)}
    readings = [
        read_actions(FUND, answer, calendars.get("XPAR"), YahooNormalizer(), DAYS[0])
        for answer in (actions(FIRST, {}), actions(LATER, late))
    ]
    found = compare_actions(readings, [reading(FIRST, DAYS), reading(LATER, DAYS)], 5)
    assert [(change.day, change.within_update_reach) for change in found] == [
        (DAYS[3], False),
        (DAYS[4], True),
    ]
