"""Compare the raw prices rebuilt from Yahoo with the ones Euronext published.

Yahoo divides every price before a split by its ratio; the normalizer
multiplies them back. This checks the result on a real fund against the raw
prices of the exchange. Run from the repository root::

    uv run python scripts/check_yahoo_splits.py LQQ.PA FR0010342592-XPAR

It reads the two providers and **writes nothing**: no store, no archive, no
file. It exits non-zero when Yahoo's bars are refused or when a close before a
split differs from Euronext's. Only the last two years or so can be checked:
Euronext serves nothing older.

A fund that split and for which Yahoo reports none is what the printed ratios
are for: Yahoo's close over Euronext's is 1 on both sides of the ex-date if
Yahoo left its history raw, and far from 1 before it if the history was
restated without a word.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import pandas as pd

from quant_backtester.data.calendars import CalendarRegistry
from quant_backtester.data.instruments import AssetType, DataType, Instrument
from quant_backtester.data.normalizer import EuronextNormalizer, YahooNormalizer
from quant_backtester.data.sources.base import RawDownload
from quant_backtester.data.sources.euronext import EuronextSource
from quant_backtester.data.sources.yahoo import YahooSource

CALENDARS_DIR = Path(__file__).resolve().parents[1] / "market_data" / "metadata" / "calendars"
"""Where the committed calendar files live."""

DEFAULT_DAYS = 700
"""Days compared by default: a little less than what Euronext serves."""

CLOSE_REL_TOLERANCE = 1e-6
"""Relative gap below which two closes agree, as in ``metadata/crosscheck.toml``."""


def compare(yahoo: pd.DataFrame, euronext: pd.DataFrame, field: str = "close") -> pd.DataFrame:
    """Return one field of the sessions both sources hold, side by side.

    Parameters
    ----------
    yahoo, euronext : pd.DataFrame
        Canonical bars of the same instrument.
    field : str
        Bar field compared.

    Returns
    -------
    pd.DataFrame
        One row per shared session with both values present, in date order:
        ``session_date``, ``yahoo``, ``euronext`` and ``ratio``, Yahoo's value
        over Euronext's.
    """
    published = dict(zip(euronext["session_date"], euronext[field], strict=True))
    shared = pd.DataFrame(
        [
            {"session_date": day, "yahoo": close, "euronext": published[day]}
            for day, close in zip(yahoo["session_date"], yahoo[field], strict=True)
            if day in published
        ],
        columns=["session_date", "yahoo", "euronext"],
    )
    shared = shared.dropna().sort_values("session_date", ignore_index=True)
    shared["ratio"] = shared["yahoo"] / shared["euronext"]
    return shared


def report(splits: Sequence[tuple[date, float]], shared: pd.DataFrame) -> tuple[list[str], bool]:
    """Describe the comparison, one period between two splits at a time.

    Parameters
    ----------
    splits : Sequence[tuple[date, float]]
        ``(ex_date, ratio)`` of every split Yahoo reports.
    shared : pd.DataFrame
        What :func:`compare` returned.

    Returns
    -------
    tuple[list[str], bool]
        The lines to print, and whether the rebuilt prices are confirmed: at
        least one shared session lies before a split, and every close of
        those sessions agrees.
    """
    if shared.empty:
        return ["no session is held by both sources: nothing was checked"], False
    first, last = shared["session_date"].iloc[0], shared["session_date"].iloc[-1]
    lines = [f"{len(shared)} shared session(s), {first} to {last}"]
    inside = [(day, ratio) for day, ratio in splits if first < day <= last]
    bounds = [first, *(day for day, _ in inside), last + timedelta(days=1)]
    for start, end in pairwise(bounds):
        part = shared.loc[(shared["session_date"] >= start) & (shared["session_date"] < end)]
        gaps = (part["ratio"] - 1).abs()
        lines.append(
            f"  {start} to {end - timedelta(days=1)}: "
            f"{int((gaps <= CLOSE_REL_TOLERANCE).sum())} of {len(part)} closes agree, "
            f"Yahoo / Euronext from {part['ratio'].min():.8f} to {part['ratio'].max():.8f}"
        )
    latest = max((day for day, _ in inside), default=None)
    if latest is None:
        return [*lines, "Yahoo reports no split inside these sessions: nothing was rebuilt"], False
    rebuilt = shared.loc[shared["session_date"] < latest]
    wrong = rebuilt.loc[(rebuilt["ratio"] - 1).abs() > CLOSE_REL_TOLERANCE]
    lines += [
        f"  {row.session_date}: Yahoo rebuilt {row.yahoo:.6f}, Euronext {row.euronext:.6f}"
        for row in wrong.tail(10).itertuples()
    ]
    verdict = "CONFIRMED" if wrong.empty else f"{len(wrong)} close(s) DIFFER"
    return [*lines, f"rebuilt closes: {len(rebuilt)} checked, {verdict}"], wrong.empty


def recorded_splits(download: RawDownload) -> list[tuple[date, float]]:
    """Return ``(ex_date, ratio)`` of the splits archived beside Yahoo's bars."""
    recorded = download.request.get("splits", [])
    if not isinstance(recorded, list):
        raise ValueError(f"unreadable splits: {recorded!r}")
    return [(date.fromisoformat(entry["ex_date"]), float(entry["ratio"])) for entry in recorded]


def main(arguments: Sequence[str] | None = None) -> int:
    """Fetch both sources, print the comparison, and return the exit code.

    Parameters
    ----------
    arguments : Sequence[str] | None
        Command-line arguments; ``None`` reads the process's.

    Returns
    -------
    int
        Zero only if rebuilt closes were compared and all agree.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("symbol", help="Yahoo symbol, e.g. LQQ.PA")
    parser.add_argument("euronext", help="Euronext <ISIN>-<MIC>, e.g. FR0010342592-XPAR")
    parser.add_argument("--calendar", default="XPAR", help="venue calendar (default XPAR)")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="calendar days compared")
    parsed = parser.parse_args(arguments)

    calendar = CalendarRegistry.from_directory(CALENDARS_DIR).get(parsed.calendar)
    # Yesterday: a session still trading has no close to compare.
    end = datetime.now(UTC).date() - timedelta(days=1)
    start = end - timedelta(days=parsed.days)
    fund = Instrument(
        id="CHECKED_FUND",
        name=parsed.symbol,
        asset_type=AssetType.ETF,
        data_type=DataType.BAR,
        currency="EUR",
        primary_source="YAHOO",
        source_symbol=parsed.symbol,
        tradable=False,
        calendar_id=parsed.calendar,
    )
    download = YahooSource().download(fund, start, end)
    splits = recorded_splits(download)
    print(f"{parsed.symbol}: Yahoo reports {len(splits)} split(s)")
    for ex_date, ratio in splits:
        print(f"  {ex_date}: ratio {ratio:g}")
    try:
        yahoo = YahooNormalizer().normalize(fund, download, calendar).bars
    except ValueError as error:
        print(f"REFUSED: {error}")
        return 1
    published = replace(fund, primary_source="EURONEXT", source_symbol=parsed.euronext)
    euronext = (
        EuronextNormalizer()
        .normalize(published, EuronextSource().download(published, start, end), calendar)
        .bars
    )
    assert yahoo is not None and euronext is not None  # both normalised a BAR
    lines, confirmed = report(splits, compare(yahoo, euronext))
    print("\n".join(lines))
    # Shown, not judged: Yahoo's opens, highs, lows and volumes differ from the
    # exchange's now and then without any split.
    for field in ("open", "high", "low", "volume"):
        shared = compare(yahoo, euronext, field)
        same = (shared["yahoo"] - shared["euronext"]).abs() <= (
            CLOSE_REL_TOLERANCE * shared["euronext"]
        )
        print(f"{field}: {int(same.sum())} of {len(shared)} agree over the whole period")
    return 0 if confirmed else 1


if __name__ == "__main__":
    raise SystemExit(main())
