"""The report of Yahoo's revisions, on archives of a few sessions and without Yahoo.

One ``network`` test runs it against the provider, on an archive altered on
purpose.
"""

from __future__ import annotations

import csv
import shutil
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import cast

import pandas as pd
import pytest
from scripts.report_yahoo_revisions import listing, main

from quant_backtester.data.instruments import Instrument, InstrumentRegistry
from quant_backtester.data.repository import MarketDataRepository
from quant_backtester.data.sources.base import RawDownload, make_fetch_id
from quant_backtester.data.sources.yahoo import YahooSource

DAYS = [date(2026, 9, day) for day in (7, 8, 9, 10, 11, 14, 15, 16, 17, 18)]
FIRST = datetime(2026, 9, 18, 20, 0, tzinfo=UTC)
TODAY = FIRST + timedelta(days=100)
REVISED = 101.0


def bars(
    at: datetime, days: list[date], instrument_id: str = "ETF_WORLD", **closes: float
) -> RawDownload:
    """Return a Yahoo answer for CW8: flat at 100, except closes given as ``d0907=101.0``."""
    index = pd.DatetimeIndex([pd.Timestamp(day) for day in days]).tz_localize("Europe/Paris")
    count = len(days)
    return RawDownload(
        instrument_id=instrument_id,
        source="YAHOO",
        fetch_id=make_fetch_id(at),
        retrieved_at_utc=at,
        frame=pd.DataFrame(
            {
                "Open": [100.0] * count,
                "High": [110.0] * count,
                "Low": [90.0] * count,
                "Close": [closes.get(f"d{day:%m%d}", 100.0) for day in days],
                "Volume": [1_000.0] * count,
            },
            index=index,
        ),
        request={
            "symbol": "CW8.PA",
            "start": days[0].isoformat(),
            "end_inclusive": days[-1].isoformat(),
        },
    )


def actions(at: datetime, dividends: dict[date, float]) -> RawDownload:
    """Return Yahoo's answer about the dividends of CW8."""
    index = pd.DatetimeIndex([pd.Timestamp(day) for day in dividends])
    return RawDownload(
        instrument_id="ETF_WORLD",
        source="YAHOO",
        fetch_id=f"{make_fetch_id(at)}-actions",
        retrieved_at_utc=at,
        frame=pd.DataFrame(
            {"Dividends": list(dividends.values())}, index=index.tz_localize("Europe/Paris")
        ),
        request={
            "symbol": "CW8.PA",
            "endpoint": "actions",
            "start": DAYS[0].isoformat(),
            "end_inclusive": DAYS[-1].isoformat(),
        },
    )


class FakeYahoo:
    """Serve today's answer, or fail like a provider that is down."""

    def __init__(self, answer: RawDownload | None) -> None:
        self.answer = answer

    def download(self, instrument: Instrument, start: date, end: date) -> RawDownload:
        """Return the answer to a request for the whole range held."""
        assert (instrument.source_symbol, start, end) == ("CW8.PA", DAYS[0], DAYS[-1])
        if self.answer is None:
            raise ConnectionError("Yahoo is down")
        return self.answer

    def download_corporate_actions(
        self, instrument: Instrument, start: date, end: date
    ) -> RawDownload:
        """Return one dividend the archive does not hold."""
        return actions(TODAY, {DAYS[1]: 0.5})


def yahoo(answer: RawDownload | None) -> YahooSource:
    return cast(YahooSource, FakeYahoo(answer))


@pytest.fixture
def store(tmp_path: Path) -> Path:
    """Return a store holding a whole history, then an update of its last sessions."""
    root = tmp_path / "store"
    root.mkdir()
    repository = MarketDataRepository(root)
    repository.save_raw(bars(FIRST, DAYS))
    repository.save_raw(actions(FIRST, {}))
    repository.save_raw(bars(FIRST + timedelta(days=1), DAYS[4:]))
    return root


def test_the_archive_alone_says_how_little_was_read_again(
    store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = listing(store)
    assert main([str(store)]) == 0
    printed = capsys.readouterr().out
    assert "ETF_WORLD (CW8.PA): 10 sessions, 2 answers from 2026-09-18 to 2026-09-19" in printed
    assert "read again in the archive: 6 (60.0%), 30 days later or more: 0 (0.0%)" in printed
    assert "sessions with a revised price: 0" in printed
    assert "today's answer" not in printed
    assert f"{len(before)} files, unchanged" in printed
    assert listing(store) == before


def test_todays_answer_shows_a_revision_no_update_would_and_is_not_archived(
    store: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = listing(store)
    target = tmp_path / "changes.csv"
    answer = bars(TODAY, DAYS, d0907=REVISED)
    assert main([str(store), "--refetch", "--csv", str(target)], yahoo(answer)) == 0
    printed = capsys.readouterr().out
    assert "with today's answer: 10 (100.0%), 30 days later or more: 10 (100.0%)" in printed
    assert "sessions with a revised price: 1" in printed
    assert "out of an update's reach: 1" in printed
    assert (
        "2026-09-07 close: 100 -> 101 (+1.0000%), between 2026-09-18 and 2026-12-27, "
        "out of an update's reach"
    ) in printed
    assert "corporate actions changed: 1" in printed
    assert (
        "2026-09-08 DIVIDEND: added (0.5), between 2026-09-18 and 2026-12-27, "
        "out of an update's reach"
    ) in printed
    assert listing(store) == before
    with target.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [(row["day"], row["field"], row["new"]) for row in rows] == [
        ("2026-09-07", "close", "101.0"),
        ("2026-09-08", "DIVIDEND", "0.5"),
    ]


def test_a_close_that_was_missing_is_shown_without_a_percentage(
    store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = bars(TODAY, DAYS, d0907=float("nan"))
    assert main([str(store), "--refetch"], yahoo(answer)) == 0
    assert "2026-09-07 close: 100 -> nan, between" in capsys.readouterr().out


def test_two_stores_are_compared_together_and_a_copied_fetch_counts_once(
    store: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "other"
    shutil.copytree(store, other)
    MarketDataRepository(other).save_raw(bars(TODAY, DAYS, d0907=REVISED))
    assert main([str(store), str(other)]) == 0
    printed = capsys.readouterr().out
    assert "10 sessions, 3 answers" in printed
    assert "sessions with a revised price: 1" in printed


def test_a_provider_that_is_down_leaves_a_report_and_fails(
    store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(store), "--refetch"], yahoo(None)) == 1
    printed = capsys.readouterr().out
    assert "! not fetched: ConnectionError: Yahoo is down" in printed
    assert "with today's answer" not in printed


def test_an_archived_answer_that_cannot_be_read_is_named_and_fails(
    store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    whole = bars(FIRST + timedelta(days=2), DAYS)
    broken = replace(whole, frame=whole.frame.drop(columns="Close"))
    MarketDataRepository(store).save_raw(broken)
    assert main([str(store)]) == 1
    printed = capsys.readouterr().out
    assert f"! fetch {broken.fetch_id} not read" in printed
    assert "10 sessions, 2 answers" in printed


def test_a_folder_that_is_no_yahoo_series_of_bars_is_left_out_and_named(
    store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repository = MarketDataRepository(store)
    repository.save_raw(bars(FIRST, DAYS, instrument_id="VIX"))
    repository.save_raw(bars(FIRST, DAYS, instrument_id="FORGOTTEN"))
    assert main([str(store)]) == 0
    printed = capsys.readouterr().out
    assert "left out: VIX in" in printed
    assert "left out: FORGOTTEN in" in printed
    assert "TOTAL 1 series" in printed


def test_an_interrupted_write_is_left_alone(
    store: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Opening the store would throw this staging folder away."""
    staging = store / ".pending" / "abc"
    staging.mkdir(parents=True)
    (staging / "bars.parquet").write_bytes(b"half written")
    before = listing(store)
    with pytest.raises(SystemExit):
        main([str(store)])
    assert "interrupted" in capsys.readouterr().err
    assert listing(store) == before


def test_a_csv_inside_a_store_an_existing_one_and_a_wrong_folder_are_refused(
    store: Path, tmp_path: Path
) -> None:
    existing = tmp_path / "kept.csv"
    existing.write_text("mine")
    for arguments in (
        [str(store), "--csv", str(store / "changes.csv")],
        [str(store), "--csv", str(existing)],
        [str(store / "raw")],
        [str(tmp_path / "absent")],
    ):
        with pytest.raises(SystemExit):
            main(arguments)
    assert existing.read_text() == "mine"


@pytest.mark.network
def test_live_yahoo_agrees_with_itself_except_where_the_archive_was_altered(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    registry = InstrumentRegistry.from_toml(
        Path(__file__).resolve().parents[2] / "research" / "SA16" / "instruments.toml"
    )
    fund = registry.get("HYG_US")
    end = datetime.now(UTC).date() - timedelta(days=10)
    start = end - timedelta(days=200)
    source = YahooSource()
    download = source.download(fund, start, end)
    column = download.frame.columns.get_loc("Close")
    altered = float(download.frame.iloc[3, column]) * 1.0001
    download.frame.iloc[3, column] = altered
    paid = source.download_corporate_actions(fund, start, end)
    assert paid is not None
    store = tmp_path / "store"
    store.mkdir()
    repository = MarketDataRepository(store)
    repository.save_raw(download)
    repository.save_raw(paid)
    before = listing(store)
    code = main([str(store), "--refetch"])
    printed = capsys.readouterr().out
    assert code == 0, printed
    assert f"with today's answer: {len(download.frame)} (100.0%)" in printed
    assert "sessions with a revised price: 1," in printed
    assert "(-0.0100%)" in printed
    assert "corporate actions changed" not in printed
    assert listing(store) == before
