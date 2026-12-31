"""What a provider changed between two readings of the same history.

The raw archive keeps every answer a provider gave. Two answers that cover the
same session are two readings of it, and comparing them says two things that
have to be said together: **what changed**, and **how much of the history was
read twice at all**. "No revision seen" on a history nobody read again is not a
result.

An update reads only the last few sessions again
(:data:`~quant_backtester.data.updater.OVERLAP_SESSIONS`), so the archive alone
says little about older sessions. A reading of the whole history, taken today
and compared in memory, covers them.

Limits, which no later reading can lift:

- nothing is known of what the provider served **before the first reading**. A
  value revised before it is, here, a value that never moved;
- a change is dated by the two readings around it, not by the day it was made;
- a value changed and changed back between two readings is not seen.

This module is pure: it opens no store, reads no clock and writes nothing.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import Enum
from itertools import pairwise

import pandas as pd

from quant_backtester.data.calendars import TradingCalendar
from quant_backtester.data.instruments import Instrument
from quant_backtester.data.normalizer import BAR_VALUE_FIELDS, Normalizer
from quant_backtester.data.revisions import detect_revisions
from quant_backtester.data.sources.base import RawDownload

ROUNDING_REL_TOLERANCE = 1e-6
"""Relative gap up to which two values are one value rounded twice.

The tolerance of ``metadata/crosscheck.toml``. Yahoo serves float32 prices,
whose neighbours are 1.2e-7 apart in relative terms.
"""

SETTLED_DAYS = 30
"""Days between two readings from which a session counts as read again *later*.

A session read twice in the same week says nothing about a history restated
months afterwards.
"""


class ChangeKind(Enum):
    """What happened to one session, or to one corporate action."""

    VALUE = "VALUE"
    """A value moved, appeared or vanished."""

    ADDED = "ADDED"
    """Served now, and absent from an earlier answer that should have held it."""

    WITHDRAWN = "WITHDRAWN"
    """Served before, and absent from an answer whose range covers it."""


@dataclass(frozen=True, slots=True)
class Change:
    """One difference between two readings.

    Attributes
    ----------
    kind : ChangeKind
        What happened.
    day : date
        Session, or ex-date of a corporate action.
    field : str
        Bar field, ``"session"`` when the whole bar came or went, or the type
        of the corporate action.
    old, new : float
        Values before and after, ``nan`` for one that was not served. Both are
        ``nan`` for a whole session.
    read_before, read_at : datetime
        UTC instants of the two readings the change lies between.
    within_update_reach : bool
        Whether an ordinary update still asked for this day when the second
        reading was taken. It holds for a corporate action too: the provider
        serves their whole history at every fetch, but an update stores only
        those of the range it asked for (``ACTION_NOT_STORED`` names the rest).
    """

    kind: ChangeKind
    day: date
    field: str
    old: float
    new: float
    read_before: datetime
    read_at: datetime
    within_update_reach: bool

    @property
    def relative(self) -> float:
        """Return ``new / old - 1``, ``nan`` when it does not exist."""
        if self.old == 0 or math.isnan(self.old) or math.isnan(self.new):
            return math.nan
        return self.new / self.old - 1

    @property
    def is_rounding(self) -> bool:
        """Return whether this is one value rounded twice, not a revision."""
        return self.kind is ChangeKind.VALUE and abs(self.relative) <= ROUNDING_REL_TOLERANCE


@dataclass(frozen=True, slots=True)
class BarReading:
    """One answer of the provider, as canonical bars.

    Attributes
    ----------
    retrieved_at_utc : datetime
        UTC instant of the answer.
    start, end : date
        Inclusive range asked for: a session inside it and not in ``bars`` was
        not served.
    bars : pd.DataFrame
        Canonical bars, one row per session.
    unpublished : frozenset[date]
        Sessions served before their close and dropped by the normalizer. They
        were served, so their absence from ``bars`` is not a withdrawal.
    """

    retrieved_at_utc: datetime
    start: date
    end: date
    bars: pd.DataFrame
    unpublished: frozenset[date] = frozenset()


@dataclass(frozen=True, slots=True)
class ActionReading:
    """One answer of the provider about corporate actions, over a whole history.

    Attributes
    ----------
    retrieved_at_utc : datetime
        UTC instant of the answer.
    events : Mapping[tuple[date, str], tuple[float, datetime]]
        ``(ex_date, action_type)`` to the value and the UTC instant the action
        took effect at, the open of its ex-date.
    """

    retrieved_at_utc: datetime
    events: Mapping[tuple[date, str], tuple[float, datetime]]


@dataclass(frozen=True, slots=True)
class BarHistory:
    """What a sequence of readings says about one series.

    Attributes
    ----------
    readings : int
        Readings compared.
    first_read_at, last_read_at : datetime | None
        UTC instants of the first and last readings, ``None`` without any.
    sessions : int
        Distinct sessions ever served.
    read_again : int
        Of these, how many a second reading covered.
    read_again_later : int
        Of these, how many were covered again :data:`SETTLED_DAYS` days or
        more after their first reading.
    changes : tuple[Change, ...]
        Every difference, in reading order, rounding included.
    """

    readings: int
    first_read_at: datetime | None
    last_read_at: datetime | None
    sessions: int
    read_again: int
    read_again_later: int
    changes: tuple[Change, ...]


def _range_asked(download: RawDownload, bars: pd.DataFrame) -> tuple[date, date] | None:
    """Return the range a download asked for, or the one it served if unrecorded."""
    start, end = download.request.get("start"), download.request.get("end_inclusive")
    if isinstance(start, str) and isinstance(end, str):
        return date.fromisoformat(start), date.fromisoformat(end)
    if bars.empty:
        return None
    return min(bars["session_date"]), max(bars["session_date"])


def read_bars(
    instrument: Instrument,
    download: RawDownload,
    calendar: TradingCalendar,
    normalizer: Normalizer,
) -> BarReading | None:
    """Return one archived answer as a reading.

    Parameters
    ----------
    instrument : Instrument
        Instrument the download belongs to, as its source knows it.
    download : RawDownload
        Bars as the provider sent them.
    calendar : TradingCalendar
        Venue calendar.
    normalizer : Normalizer
        The source's. Comparing canonical bars rather than raw columns keeps a
        split, which restates every earlier price, from reading as a revision
        of each of them.

    Returns
    -------
    BarReading | None
        ``None`` for an empty answer that does not say what was asked.

    Raises
    ------
    ValueError
        If the normalizer refuses the download.
    """
    data = normalizer.normalize(instrument, download, calendar)
    if data.bars is None:
        raise ValueError(f"fetch {download.fetch_id} holds no bars")
    asked = _range_asked(download, data.bars)
    if asked is None:
        return None
    return BarReading(
        retrieved_at_utc=download.retrieved_at_utc,
        start=asked[0],
        end=asked[1],
        bars=data.bars,
        unpublished=frozenset(data.rejected.unpublished),
    )


def read_actions(
    instrument: Instrument,
    download: RawDownload,
    calendar: TradingCalendar,
    normalizer: Normalizer,
    since: date,
) -> ActionReading:
    """Return one archived answer about corporate actions as a reading.

    Parameters
    ----------
    instrument : Instrument
        Instrument the download belongs to, as its source knows it.
    download : RawDownload
        Actions as the provider sent them, over its whole history.
    calendar : TradingCalendar
        Venue calendar.
    normalizer : Normalizer
        The source's.
    since : date
        First ex-date compared. The range an update asked for is replaced:
        Yahoo ignores it and always serves everything.

    Returns
    -------
    ActionReading
        The actions already in effect when they were read.

    Raises
    ------
    ValueError
        If the normalizer refuses the download.
    """
    whole = replace(
        download,
        request={
            **download.request,
            "start": since.isoformat(),
            "end_inclusive": download.retrieved_at_utc.date().isoformat(),
        },
    )
    actions = normalizer.normalize(instrument, whole, calendar).corporate_actions
    if actions is None:
        raise ValueError(f"fetch {download.fetch_id} holds no corporate actions")
    return ActionReading(
        retrieved_at_utc=download.retrieved_at_utc,
        events={
            (row["ex_date"], str(row["action_type"])): (
                float(row["value"]),
                row["available_at_utc"],
            )
            for row in actions.to_dict("records")
        },
    )


def _reach(sessions: Sequence[date], overlap_sessions: int) -> date | None:
    """Return the first session an update of a series holding these would ask for."""
    ordered = sorted(sessions)
    return ordered[max(0, len(ordered) - 1 - overlap_sessions)] if ordered else None


def compare_bars(readings: Sequence[BarReading], overlap_sessions: int) -> BarHistory:
    """Compare every reading of a series with the ones before it.

    Parameters
    ----------
    readings : Sequence[BarReading]
        Readings of one series, in any order.
    overlap_sessions : int
        Sessions an update reads again before the last one it holds: what tells
        a change an update would meet from one it never looks at.

    Returns
    -------
    BarHistory
        How much was read again, and every difference. A session is compared
        with the last answer that covered it, so a value revised twice is two
        changes and a value that stayed revised is one.
    """
    ordered = sorted(readings, key=lambda reading: reading.retrieved_at_utc)
    first_read: dict[date, datetime] = {}
    last_read: dict[date, datetime] = {}
    held: dict[date, dict[str, object]] = {}  # the last bar served for each session
    withdrawn: set[date] = set()
    changes: list[Change] = []
    for position, reading in enumerate(ordered):
        at = reading.retrieved_at_utc
        served = {
            row["session_date"]: {str(column): value for column, value in row.items()}
            for row in reading.bars.to_dict("records")
        }
        reach = _reach([day for day in held if day not in withdrawn], overlap_sessions)

        covered = [
            day
            for day in sorted(held)
            if reading.start <= day <= reading.end and day not in reading.unpublished
        ]
        # (kind, session, field, old, new, instant of the reading it is compared with)
        found: list[tuple[ChangeKind, date, str, float, float, datetime]] = []
        whole_bar = ("session", math.nan, math.nan)
        for day in covered:
            if day not in served and day not in withdrawn:
                found.append((ChangeKind.WITHDRAWN, day, *whole_bar, last_read[day]))
                withdrawn.add(day)
        for day, bar in served.items():
            if day in withdrawn:
                found.append((ChangeKind.ADDED, day, *whole_bar, last_read[day]))
                withdrawn.discard(day)
            elif day not in held:
                # Late only if an earlier answer covered it once it had closed.
                missed = [
                    earlier.retrieved_at_utc
                    for earlier in ordered[:position]
                    if earlier.start <= day <= earlier.end
                    and day not in earlier.unpublished
                    and bar["close_available_at_utc"] <= earlier.retrieved_at_utc
                ]
                if missed:
                    found.append((ChangeKind.ADDED, day, *whole_bar, missed[-1]))
        shared = [day for day in covered if day in served]
        if shared:
            stored = pd.DataFrame([held[day] for day in shared])
            again = pd.DataFrame([served[day] for day in shared])
            # One series may carry two identifiers in two stores.
            again["instrument_id"] = stored["instrument_id"].iloc[0]
            stored["instrument_id"] = stored["instrument_id"].iloc[0]
            revisions = detect_revisions(
                stored,
                again,
                table="bars",
                key_column="session_date",
                value_columns=BAR_VALUE_FIELDS,
                new_fetch_id=str(again["source_fetch_id"].iloc[0]),
                detected_at_utc=at,
            )
            found += [
                (
                    ChangeKind.VALUE,
                    row["observation_date"],
                    str(row["field"]),
                    float(row["old_value"]),
                    float(row["new_value"]),
                    last_read[row["observation_date"]],
                )
                for row in revisions.to_dict("records")
            ]
        changes += [
            Change(*difference, at, reach is None or difference[1] >= reach)
            for difference in sorted(found, key=lambda difference: difference[1])
        ]
        held.update(served)
        for day in {*covered, *served}:
            first_read.setdefault(day, at)
            last_read[day] = at
    delays = [last_read[day] - first_read[day] for day in held]
    return BarHistory(
        readings=len(ordered),
        first_read_at=ordered[0].retrieved_at_utc if ordered else None,
        last_read_at=ordered[-1].retrieved_at_utc if ordered else None,
        sessions=len(held),
        read_again=sum(delay > timedelta(0) for delay in delays),
        read_again_later=sum(delay >= timedelta(days=SETTLED_DAYS) for delay in delays),
        changes=tuple(changes),
    )


def compare_actions(
    readings: Sequence[ActionReading], bars: Sequence[BarReading], overlap_sessions: int
) -> tuple[Change, ...]:
    """Compare every reading of the corporate actions with the one before it.

    Parameters
    ----------
    readings : Sequence[ActionReading]
        Readings of one instrument, in any order. Each covers the whole
        history.
    bars : Sequence[BarReading]
        Readings of its bars: the sessions held at a reading are what decides
        how far back the next update asks.
    overlap_sessions : int
        As for :func:`compare_bars`.

    Returns
    -------
    tuple[Change, ...]
        Every action added after it took effect, withdrawn, or whose value
        moved, in reading order. An action that took effect between the two
        readings is new and is not a change.
    """
    ordered = sorted(readings, key=lambda reading: reading.retrieved_at_utc)
    changes: list[Change] = []
    for before, after in pairwise(ordered):
        held = {
            day
            for reading in bars
            if reading.retrieved_at_utc <= before.retrieved_at_utc
            for day in reading.bars["session_date"]
        }
        reach = _reach(list(held), overlap_sessions)
        for key in sorted(before.events.keys() | after.events.keys()):
            day, action_type = key
            old, new = before.events.get(key), after.events.get(key)
            if new is None:
                kind = ChangeKind.WITHDRAWN
            elif old is None:
                if new[1] > before.retrieved_at_utc:
                    continue
                kind = ChangeKind.ADDED
            elif old[0] != new[0]:
                kind = ChangeKind.VALUE
            else:
                continue
            changes.append(
                Change(
                    kind,
                    day,
                    action_type,
                    math.nan if old is None else old[0],
                    math.nan if new is None else new[0],
                    before.retrieved_at_utc,
                    after.retrieved_at_utc,
                    reach is None or day >= reach,
                )
            )
    return tuple(changes)
