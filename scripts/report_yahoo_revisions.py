"""Report what Yahoo changed in the histories we hold, and how much was read again.

An update reads the last five sessions again and nothing older, so a value
Yahoo revises further back goes unseen. This compares every archived answer
with the ones before it and, with ``--refetch``, with the whole history as
Yahoo serves it now. Run from the repository root::

    uv run python scripts/report_yahoo_revisions.py STORE [STORE ...] --refetch

``STORE`` is a market data root: the folder that holds ``raw/``. Several can be
given; the answers about one Yahoo symbol are then compared together, since a
fetch of September in one store and one of October in another are two readings
of the same history.

**It writes in no store.** The new answers stay in memory: nothing is archived,
promoted or replaced. The stores are listed before and after, and the last
lines say whether a file moved. ``--csv FILE`` writes every difference to a new
file, which must be outside the stores.

Instruments and calendars are those of this checkout, not those of the stores.
Nothing here says what Yahoo served before the first archived answer.

The exit code is zero when everything was read, whether or not a revision was
found, and one when an answer could not be read or fetched, or a store changed
during the run: the report is then incomplete.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from SA16_download_data import REGISTRY_PARTS  # noqa: E402

from quant_backtester.data.calendars import CalendarRegistry, TradingCalendar  # noqa: E402
from quant_backtester.data.instruments import (  # noqa: E402
    DataType,
    Instrument,
    InstrumentRegistry,
)
from quant_backtester.data.normalizer import YahooNormalizer  # noqa: E402
from quant_backtester.data.repository import PENDING, MarketDataRepository  # noqa: E402
from quant_backtester.data.revision_history import (  # noqa: E402
    SETTLED_DAYS,
    ActionReading,
    BarHistory,
    BarReading,
    Change,
    ChangeKind,
    compare_actions,
    compare_bars,
    read_actions,
    read_bars,
)
from quant_backtester.data.sources.base import RawDownload  # noqa: E402
from quant_backtester.data.sources.yahoo import YahooSource  # noqa: E402
from quant_backtester.data.updater import OVERLAP_SESSIONS  # noqa: E402

SOURCE = YahooSource.source_id
CALENDARS_DIR = ROOT / "market_data" / "metadata" / "calendars"
SHOWN_CHANGES = 5
"""Largest differences printed per series; ``--csv`` holds them all."""

CSV_COLUMNS = (
    "instrument_id",
    "symbol",
    "kind",
    "day",
    "field",
    "old",
    "new",
    "relative",
    "rounding",
    "within_update_reach",
    "read_before_utc",
    "read_at_utc",
)


@dataclass
class Series:
    """One Yahoo symbol, with every archived answer about it.

    Attributes
    ----------
    instrument : Instrument
        The instrument as Yahoo knows it.
    calendar : TradingCalendar
        Its venue's.
    bars : list[RawDownload]
        Archived bars, in no particular order.
    actions : list[RawDownload]
        Archived corporate actions, likewise.
    """

    instrument: Instrument
    calendar: TradingCalendar
    bars: list[RawDownload] = field(default_factory=list)
    actions: list[RawDownload] = field(default_factory=list)


@dataclass(frozen=True)
class Report:
    """What was found about one series.

    Attributes
    ----------
    archive : BarHistory
        The archived answers compared with each other.
    full : BarHistory
        The same with the answer fetched now; equal to ``archive`` without it.
    actions : tuple[Change, ...]
        Differences between the answers about corporate actions.
    refetched : bool
        Whether today's answer is part of ``full``.
    problems : tuple[str, ...]
        Answers that could not be read or fetched.
    """

    archive: BarHistory
    full: BarHistory
    actions: tuple[Change, ...]
    refetched: bool
    problems: tuple[str, ...]


def listing(store: Path) -> dict[str, tuple[int, int]]:
    """Return the size and modification time of every file of a store."""
    return {
        path.relative_to(store).as_posix(): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in sorted(store.rglob("*"))
        if path.is_file()
    }


def open_store(store: Path) -> MarketDataRepository:
    """Open a store that opening does not change.

    Raises
    ------
    ValueError
        If the folder holds no Yahoo archive, or an unfinished write: opening
        it would finish or discard that write.
    """
    if not (store / "raw" / SOURCE).is_dir():
        raise ValueError(f"{store} holds no raw/{SOURCE}: give the folder that holds raw/")
    pending = store / PENDING
    if pending.is_dir() and any(pending.iterdir()):
        raise ValueError(
            f"{store} has a write in progress or interrupted ({PENDING}/ is not empty), and "
            "opening it would settle it. Wait for the update to end, or run it again first"
        )
    return MarketDataRepository(store)


def collect(
    stores: Sequence[Path], registry: InstrumentRegistry, calendars: CalendarRegistry
) -> tuple[dict[str, Series], list[str]]:
    """Gather the archived Yahoo answers of every store, by symbol.

    Parameters
    ----------
    stores : Sequence[Path]
        Market data roots, only read.
    registry : InstrumentRegistry
        Declares the instruments.
    calendars : CalendarRegistry
        Holds their venues.

    Returns
    -------
    tuple[dict[str, Series], list[str]]
        The series, and a line per archived folder left out. A store copied
        from another holds the same fetches: each is counted once.

    Raises
    ------
    ValueError
        As :func:`open_store`.
    """
    series: dict[str, Series] = {}
    left_out: list[str] = []
    seen: set[tuple[str, str]] = set()
    for store in stores:
        repository = open_store(store)
        for folder in sorted((store / "raw" / SOURCE).iterdir()):
            if folder.name not in registry:
                left_out.append(f"{folder.name} in {store}: not declared in this checkout")
                continue
            declared = registry.get(folder.name)
            if (
                SOURCE not in declared.sources
                or declared.data_type is not DataType.BAR
                or declared.calendar_id is None
            ):
                left_out.append(f"{folder.name} in {store}: no longer a {SOURCE} series of bars")
                continue
            instrument = declared.for_source(SOURCE)
            for fetch_id in repository.list_raw_fetches(folder.name, SOURCE):
                download = repository.load_raw(folder.name, SOURCE, fetch_id)
                symbol = str(download.request.get("symbol", instrument.source_symbol))
                if symbol != instrument.source_symbol:
                    left_out.append(
                        f"{folder.name} fetch {fetch_id}: asked for {symbol}, "
                        f"now {instrument.source_symbol}"
                    )
                    continue
                if (symbol, fetch_id) in seen:
                    continue
                seen.add((symbol, fetch_id))
                entry = series.setdefault(
                    symbol, Series(instrument, calendars.get(declared.calendar_id))
                )
                is_actions = download.request.get("endpoint") == "actions"
                (entry.actions if is_actions else entry.bars).append(download)
    return series, left_out


def examine(series: Series, source: YahooSource | None) -> Report:
    """Compare every answer about one series, and one fetched now if asked.

    Parameters
    ----------
    series : Series
        The archived answers.
    source : YahooSource | None
        Asked for the whole range held, bars and actions; ``None`` to compare
        the archive alone.

    Returns
    -------
    Report
        What was found. An answer that cannot be read or fetched is a problem
        of the report, not an exception: the other series are still examined.
    """
    problems: list[str] = []
    normalizer = YahooNormalizer()

    def bar_reading(download: RawDownload) -> BarReading | None:
        instrument = _as_downloaded(series.instrument, download)
        return read_bars(instrument, download, series.calendar, normalizer)

    archived: list[BarReading] = []
    for download in series.bars:
        try:
            reading = bar_reading(download)
        except ValueError as error:
            problems.append(f"fetch {download.fetch_id} not read: {error}")
            continue
        if reading is not None:
            archived.append(reading)
    archive = compare_bars(archived, OVERLAP_SESSIONS)
    days = [day for reading in archived for day in reading.bars["session_date"]]
    if not days:
        return Report(archive, archive, (), False, (*problems, "no archived bar to compare"))

    everything = list(archived)
    actions = list(series.actions)
    if source is not None:
        try:
            fetched = bar_reading(source.download(series.instrument, min(days), max(days)))
            if fetched is None or fetched.bars.empty:
                raise ValueError("Yahoo served no bar")
            everything.append(fetched)
            fetched_actions = source.download_corporate_actions(
                series.instrument, min(days), max(days)
            )
            if fetched_actions is not None:
                actions.append(fetched_actions)
        except Exception as error:  # reported, and the exit code says so
            problems.append(f"not fetched: {type(error).__name__}: {error}")

    action_readings: list[ActionReading] = []
    for download in actions:
        try:
            action_readings.append(
                read_actions(
                    _as_downloaded(series.instrument, download),
                    download,
                    series.calendar,
                    normalizer,
                    min(days),
                )
            )
        except ValueError as error:
            problems.append(f"actions {download.fetch_id} not read: {error}")
    return Report(
        archive=archive,
        full=compare_bars(everything, OVERLAP_SESSIONS),
        actions=compare_actions(action_readings, everything, OVERLAP_SESSIONS),
        refetched=len(everything) > len(archived),
        problems=tuple(problems),
    )


def _as_downloaded(instrument: Instrument, download: RawDownload) -> Instrument:
    """Return the instrument under the identifier the download was archived with."""
    return replace(instrument, id=download.instrument_id)


def _share(part: int, whole: int) -> str:
    """Return a count with its share, never rounded up to 100%."""
    if whole == 0:
        return "0"
    percent = 100 * part / whole
    return f"{part} ({percent if part == whole else min(percent, 99.9):.1f}%)"


def _size(change: Change) -> float:
    """Return how large a change is, a value that came or went being the largest."""
    return math.inf if math.isnan(change.relative) else abs(change.relative)


def _sessions(changes: Sequence[Change]) -> int:
    """Return how many distinct sessions the changes concern."""
    return len({change.day for change in changes})


def _described(change: Change) -> str:
    """Return one change as a readable line."""
    if change.kind is ChangeKind.VALUE:
        what = f"{change.old:.10g} -> {change.new:.10g}"
        if not math.isnan(change.relative):
            what += f" ({change.relative:+.4%})"
    else:
        value = change.new if change.kind is ChangeKind.ADDED else change.old
        what = change.kind.value.lower() + ("" if math.isnan(value) else f" ({value:.6g})")
    unseen = "" if change.within_update_reach else ", out of an update's reach"
    return (
        f"{change.day} {change.field}: {what}, between {change.read_before:%Y-%m-%d} "
        f"and {change.read_at:%Y-%m-%d}{unseen}"
    )


def report_lines(symbol: str, instrument_id: str, report: Report) -> list[str]:
    """Describe one series: what was read again first, what changed after.

    Parameters
    ----------
    symbol, instrument_id : str
        The series.
    report : Report
        What :func:`examine` found.

    Returns
    -------
    list[str]
        The lines to print.
    """
    archive, full = report.archive, report.full
    if full.first_read_at is None or full.last_read_at is None:
        return [f"{instrument_id} ({symbol})", *(f"  ! {text}" for text in report.problems)]
    lines = [
        f"{instrument_id} ({symbol}): {full.sessions} sessions, {full.readings} answers "
        f"from {full.first_read_at:%Y-%m-%d} to {full.last_read_at:%Y-%m-%d}",
        f"  read again in the archive: {_share(archive.read_again, archive.sessions)}, "
        f"{SETTLED_DAYS} days later or more: {_share(archive.read_again_later, archive.sessions)}",
    ]
    if report.refetched:
        lines.append(
            f"  with today's answer: {_share(full.read_again, full.sessions)}, "
            f"{SETTLED_DAYS} days later or more: {_share(full.read_again_later, full.sessions)}"
        )
    values = [change for change in full.changes if change.kind is ChangeKind.VALUE]
    revised = [change for change in values if not change.is_rounding]
    prices = [change for change in revised if change.field != "volume"]
    volumes = [change for change in revised if change.field == "volume"]
    whole = [change for change in full.changes if change.kind is not ChangeKind.VALUE]
    unseen = [change for change in prices + whole if not change.within_update_reach]
    lines.append(
        f"  sessions with a revised price: {_sessions(prices)}, a revised volume: "
        f"{_sessions(volumes)}, rounding only: "
        f"{_sessions(values) - _sessions(revised)}; added late: "
        f"{sum(change.kind is ChangeKind.ADDED for change in whole)}, withdrawn: "
        f"{sum(change.kind is ChangeKind.WITHDRAWN for change in whole)}"
    )
    if prices or whole:
        lines.append(f"  of these prices and sessions, out of an update's reach: {len(unseen)}")
    shown = sorted(prices + whole, key=_size, reverse=True)
    lines += [f"    {_described(change)}" for change in shown[:SHOWN_CHANGES]]
    if len(shown) > SHOWN_CHANGES:
        lines.append(f"    and {len(shown) - SHOWN_CHANGES} more")
    revised_actions = [change for change in report.actions if not change.is_rounding]
    if revised_actions:
        lines.append(f"  corporate actions changed: {len(revised_actions)}")
        lines += [f"    {_described(change)}" for change in revised_actions[:SHOWN_CHANGES]]
        if len(revised_actions) > SHOWN_CHANGES:
            lines.append(f"    and {len(revised_actions) - SHOWN_CHANGES} more")
    return [*lines, *(f"  ! {text}" for text in report.problems)]


def summary_line(reports: Sequence[Report]) -> str:
    """Return the line that totals every series."""
    sessions = sum(report.full.sessions for report in reports)
    again = sum(report.full.read_again_later for report in reports)
    archive = sum(report.archive.read_again_later for report in reports)
    prices = sum(
        _sessions(
            [
                change
                for change in report.full.changes
                if change.kind is ChangeKind.VALUE
                and change.field != "volume"
                and not change.is_rounding
            ]
        )
        for report in reports
    )
    return (
        f"TOTAL {len(reports)} series, {sessions} sessions; read again {SETTLED_DAYS} days "
        f"later or more: {_share(again, sessions)}, of which by the archive alone "
        f"{_share(archive, sessions)}; sessions with a revised price: {prices}"
    )


def write_csv(path: Path, rows: Sequence[tuple[str, str, Change]]) -> None:
    """Write every difference to a new file, one per line, rounding included."""
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(CSV_COLUMNS)
        for symbol, instrument_id, change in rows:
            writer.writerow(
                [
                    instrument_id,
                    symbol,
                    change.kind.value,
                    change.day.isoformat(),
                    change.field,
                    repr(change.old),
                    repr(change.new),
                    repr(change.relative),
                    change.is_rounding,
                    change.within_update_reach,
                    change.read_before.isoformat(),
                    change.read_at.isoformat(),
                ]
            )


def main(arguments: Sequence[str] | None = None, source: YahooSource | None = None) -> int:
    """Compare the answers, print the report, and return the exit code.

    Parameters
    ----------
    arguments : Sequence[str] | None
        Command-line arguments; ``None`` reads the process's.
    source : YahooSource | None
        What ``--refetch`` asks; ``None`` for Yahoo itself.

    Returns
    -------
    int
        Zero if every answer was read and no store changed, one otherwise.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("stores", nargs="+", type=Path, metavar="STORE")
    parser.add_argument(
        "--refetch",
        action="store_true",
        help="also compare with the whole history as Yahoo serves it now, kept in memory",
    )
    parser.add_argument("--csv", type=Path, metavar="FILE", help="write every difference here")
    parsed = parser.parse_args(arguments)
    stores = list(dict.fromkeys(store.expanduser().resolve() for store in parsed.stores))
    target = None if parsed.csv is None else parsed.csv.expanduser().resolve()
    if target is not None:
        if any(target.is_relative_to(store) for store in stores):
            parser.error(f"{target} is inside a store, and this writes in no store")
        if target.exists() or not target.parent.is_dir():
            parser.error(f"{target} must be a new file in an existing folder")

    registry = InstrumentRegistry(
        [entry for part in REGISTRY_PARTS for entry in InstrumentRegistry.from_toml(part)]
    )
    calendars = CalendarRegistry.from_directory(CALENDARS_DIR)
    before = {store: listing(store) for store in stores}
    try:
        series, left_out = collect(stores, registry, calendars)
    except ValueError as error:
        parser.error(str(error))
    asked = (source or YahooSource()) if parsed.refetch else None
    reports: list[Report] = []
    rows: list[tuple[str, str, Change]] = []
    for symbol, entry in series.items():
        report = examine(entry, asked)
        reports.append(report)
        rows += [
            (symbol, entry.instrument.id, change)
            for change in (*report.full.changes, *report.actions)
        ]
        print("\n".join(report_lines(symbol, entry.instrument.id, report)))
    for line in left_out:
        print(f"left out: {line}")
    print(summary_line(reports))
    if target is not None:
        write_csv(target, rows)
        print(f"{len(rows)} difference(s) written to {target}")
    changed = [store for store in stores if listing(store) != before[store]]
    for store in stores:
        state = "CHANGED during this run" if store in changed else "unchanged"
        print(f"{store}: {len(before[store])} files, {state}")
    return int(bool(changed) or any(report.problems for report in reports))


if __name__ == "__main__":
    raise SystemExit(main())
