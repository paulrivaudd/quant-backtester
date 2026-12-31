"""The update script on a temporary tree: what it writes, prints and returns.

Only Yahoo's answers and the clock are faked. The committed metadata, the
adapter, the normalizer, the validator and the store are the real ones.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path

import pandas as pd
import pytest

from quant_backtester.data.instruments import InstrumentRegistry
from quant_backtester.data.normalizer import NORMALIZERS
from quant_backtester.data.repository import MarketDataRepository
from quant_backtester.data.sources import yahoo as yahoo_module
from quant_backtester.data.sources.yahoo import YahooSource
from quant_backtester.data.updater import HistoryCoverage, MarketDataUpdater
from quant_backtester.data.validator import Severity, ValidationIssue, ValidationReport
from scripts import accept_revision, update_market_data

SESSIONS = [date(2026, 3, day) for day in (2, 3, 4, 5, 6, 9, 10, 11, 12, 13)]
"""Two ordinary weeks, open in Paris and in New York alike."""

Run = Callable[..., tuple[int, list[str]]]

INSTRUMENTS = """
[[instrument]]
id = "FUND"
name = "A Paris fund"
asset_type = "ETF"
data_type = "BAR"
currency = "EUR"
primary_source = "YAHOO"
source_symbol = "FUND.PA"
calendar_id = "XPAR"
tradable = true
first_session = 2026-03-02
history_basis = "ASSUMED_UNREVISED"
history_note = "Synthetic."

[[instrument]]
id = "INDEX"
name = "A New York index"
asset_type = "INDEX"
data_type = "BAR"
currency = "USD"
primary_source = "YAHOO"
source_symbol = "^INDEX"
calendar_id = "XNYS"
tradable = false
first_session = 2026-03-02
history_basis = "ASSUMED_UNREVISED"
history_note = "Synthetic."
"""


class FakeYahoo:
    """What Yahoo knows of the two instruments, and every symbol asked of it.

    Attributes
    ----------
    now : datetime
        UTC instant the script believes it runs at; each read adds a second.
    closes : dict[str, dict[date, float]]
        Close of each session, by symbol.
    highs : dict[str, dict[date, float]]
        Highs that are not the close, by symbol.
    dividends : dict[date, float]
        Dividends of the fund, by ex-date.
    down : set[str]
        Symbols whose request fails.
    asked : list[str]
        Symbols requested, in order.
    """

    def __init__(self) -> None:
        self.now = datetime(2026, 3, 13, 22, 0, tzinfo=UTC)
        self.closes = {
            symbol: {day: base + index for index, day in enumerate(SESSIONS)}
            for symbol, base in (("FUND.PA", 100.0), ("^INDEX", 5_000.0))
        }
        self.highs: dict[str, dict[date, float]] = {}
        self.dividends: dict[date, float] = {}
        self.down: set[str] = set()
        self.asked: list[str] = []

    def clock(self) -> datetime:
        """Return the current instant and move on by one second."""
        instant = self.now
        self.now = instant + timedelta(seconds=1)
        return instant

    def ticker(self, symbol: str) -> FakeTicker:
        """Stand in for ``yfinance.Ticker``."""
        self.asked.append(symbol)
        if symbol in self.down:
            raise ConnectionError("provider is down")
        return FakeTicker(self, symbol)


class FakeTicker:
    """One symbol of :class:`FakeYahoo`, in the shape ``yfinance`` returns."""

    def __init__(self, provider: FakeYahoo, symbol: str) -> None:
        self._provider = provider
        self._symbol = symbol
        self._zone = "Europe/Paris" if symbol.endswith(".PA") else "America/New_York"
        self.history_metadata: Mapping[str, str] = {"exchangeTimezoneName": self._zone}

    def _index(self, days: list[date]) -> pd.DatetimeIndex:
        return pd.DatetimeIndex([pd.Timestamp(day, tz=self._zone) for day in days])

    @property
    def actions(self) -> pd.DataFrame:
        """Return every dividend known now, whatever its date."""
        days = sorted(self._provider.dividends)
        values = [self._provider.dividends[day] for day in days]
        return pd.DataFrame({"Dividends": values}, index=self._index(days))

    def history(self, *, start: date, end: date, **_: object) -> pd.DataFrame:
        """Return the daily bars of ``[start, end[``."""
        closes = self._provider.closes[self._symbol]
        highs = self._provider.highs.get(self._symbol, {})
        days = [day for day in sorted(closes) if start <= day < end]
        frame = {
            column: [closes[day] for day in days]
            for column in ("Open", "Low", "Close", "Adj Close")
        }
        frame["High"] = [highs.get(day, closes[day]) for day in days]
        frame["Volume"] = [1_000.0] * len(days)
        return pd.DataFrame(frame, index=self._index(days))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Return a market data root: the committed metadata, two synthetic instruments."""
    root = tmp_path / "market_data"
    shutil.copytree(update_market_data.ROOT / "metadata", root / "metadata")
    (root / "metadata" / "instruments.toml").write_text(INSTRUMENTS, encoding="utf-8")
    return root


@pytest.fixture
def yahoo(root: Path, monkeypatch: pytest.MonkeyPatch) -> FakeYahoo:
    """Point the script at the temporary root and at a fake Yahoo, on a fixed clock."""
    provider = FakeYahoo()
    monkeypatch.setattr(yahoo_module.yfinance, "Ticker", provider.ticker)
    monkeypatch.setattr(update_market_data, "ROOT", root)
    monkeypatch.setitem(
        update_market_data.SOURCES, "YAHOO", partial(YahooSource, clock=provider.clock)
    )
    monkeypatch.setattr(
        update_market_data, "MarketDataUpdater", partial(MarketDataUpdater, clock=provider.clock)
    )
    return provider


@pytest.fixture
def run(
    yahoo: FakeYahoo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Run:
    """Return a call of the script: its arguments in, its exit code and lines out."""

    def call(*arguments: str) -> tuple[int, list[str]]:
        monkeypatch.setattr(sys, "argv", ["update_market_data.py", *arguments])
        code = update_market_data.main()
        return code, capsys.readouterr().out.splitlines()

    return call


JOURNAL = "applied_fetches.parquet"
"""The one clean file a fetch that brings nothing new still extends: it names it."""


def clean_files(root: Path) -> dict[str, bytes]:
    """Return every file of the clean layer, by name."""
    clean = root / "clean"
    return {
        path.relative_to(clean).as_posix(): path.read_bytes()
        for path in sorted(clean.rglob("*"))
        if path.is_file()
    }


def raw_files(root: Path) -> set[str]:
    """Return the names of the archived responses."""
    raw = root / "raw"
    return {path.relative_to(raw).as_posix() for path in raw.rglob("*") if path.is_file()}


def test_an_update_writes_every_series_and_a_second_one_changes_nothing(
    root: Path, run: Run
) -> None:
    code, lines = run()

    assert code == 0
    assert [line.split()[:2] for line in lines] == [["FUND", "written"], ["INDEX", "written"]]
    repository = MarketDataRepository(root)
    assert repository.last_date("FUND") == repository.last_date("INDEX") == SESSIONS[-1]
    stored, archived = clean_files(root), raw_files(root)

    code, _ = run()

    assert code == 0
    again = clean_files(root)
    assert again.pop(JOURNAL) != stored.pop(JOURNAL)
    assert again == stored and "bars/FUND.parquet" in stored
    # The second answer is archived beside the first, which is left alone.
    assert archived < raw_files(root)


def test_an_update_adds_the_sessions_closed_since_the_last_one(
    root: Path, yahoo: FakeYahoo, run: Run
) -> None:
    """On Thursday evening Friday has no close, whatever the provider serves."""
    yahoo.now = datetime(2026, 3, 12, 22, 0, tzinfo=UTC)
    run()
    assert MarketDataRepository(root).last_date("FUND") == SESSIONS[-2]
    yahoo.now = datetime(2026, 3, 13, 22, 0, tzinfo=UTC)
    assert run()[0] == 0
    assert MarketDataRepository(root).last_date("FUND") == SESSIONS[-1]


def test_only_restricts_the_run_to_one_instrument(root: Path, yahoo: FakeYahoo, run: Run) -> None:
    code, lines = run("--only", "INDEX")
    assert code == 0 and len(lines) == 1
    assert set(yahoo.asked) == {"^INDEX"}
    assert MarketDataRepository(root).last_date("FUND") is None


def test_an_unknown_instrument_is_refused_before_any_request(yahoo: FakeYahoo, run: Run) -> None:
    with pytest.raises(KeyError, match="TYPO"):
        run("--only", "TYPO")
    assert yahoo.asked == []


def test_an_instrument_that_raises_does_not_stop_the_next_one(
    root: Path, yahoo: FakeYahoo, run: Run
) -> None:
    yahoo.down = {"FUND.PA"}
    code, lines = run()
    assert code == 1
    assert lines[0].split(maxsplit=2) == ["FUND", "RAISED", "ConnectionError: provider is down"]
    assert lines[1].startswith("INDEX") and "written" in lines[1]
    assert MarketDataRepository(root).last_date("INDEX") == SESSIONS[-1]


def test_a_refused_series_is_explained_archived_and_not_stored(
    root: Path, yahoo: FakeYahoo, run: Run
) -> None:
    yahoo.highs = {"FUND.PA": {SESSIONS[3]: 1.0}}  # a high under its own close
    code, lines = run()
    assert code == 1
    assert "REFUSED" in lines[0]
    assert lines[1].startswith(f"    ERROR OHLC_ORDER {SESSIONS[3]}: ")
    assert "written" in lines[-1]
    assert MarketDataRepository(root).last_date("FUND") is None
    assert any(name.startswith("YAHOO/FUND") for name in raw_files(root))


def test_a_late_dividend_is_named_until_the_archive_command_stores_it(
    root: Path, yahoo: FakeYahoo, run: Run
) -> None:
    run("--only", "FUND")
    yahoo.dividends = {SESSIONS[1]: 2.0}  # older than the sessions an update asks for again

    code, lines = run("--only", "FUND")

    assert code == 0  # a warning: the bars are good
    assert lines[1].startswith(f"    WARNING ACTION_NOT_STORED {SESSIONS[1]}: ")
    assert MarketDataRepository(root).load_corporate_actions("FUND").empty

    code, lines = run("--archive", "--only", "FUND")

    assert code == 0 and len(lines) == 1
    actions = MarketDataRepository(root).load_corporate_actions("FUND")
    assert list(actions["ex_date"]) == [SESSIONS[1]]


def test_a_rebuild_gives_the_same_bytes_and_asks_the_provider_nothing(
    root: Path, yahoo: FakeYahoo, run: Run
) -> None:
    yahoo.dividends = {SESSIONS[4]: 2.0}
    yahoo.now = datetime(2026, 3, 11, 22, 0, tzinfo=UTC)
    run()
    yahoo.now = datetime(2026, 3, 13, 22, 0, tzinfo=UTC)
    run()
    stored, archived = clean_files(root), raw_files(root)
    yahoo.asked.clear()

    code, lines = run("--rebuild")

    assert code == 0 and all("written" in line for line in lines)
    assert clean_files(root) == stored
    assert raw_files(root) == archived and yahoo.asked == []


def test_rebuilding_and_archiving_together_is_a_usage_error(
    root: Path, yahoo: FakeYahoo, run: Run
) -> None:
    with pytest.raises(SystemExit) as stopped:
        run("--rebuild", "--archive")
    assert stopped.value.code == 2
    assert yahoo.asked == [] and not (root / "raw").exists()


def test_coverage_says_what_is_missing_and_fetches_nothing(yahoo: FakeYahoo, run: Run) -> None:
    code, lines = run("--coverage")
    assert code == 0
    assert "nothing stored" in lines[0] and "0 fetch(es)" in lines[0]
    assert lines[0].endswith("MISSING before 2026-03-02 -> 2026-03-13")
    assert yahoo.asked == []

    del yahoo.closes["FUND.PA"][SESSIONS[4]]  # a session the provider has no bar for
    run()
    yahoo.asked.clear()

    code, lines = run("--coverage")

    assert code == 0
    assert "2026-03-02 -> 2026-03-13" in lines[0]
    assert lines[0].endswith("MISSING 1 unreviewed session(s) inside")
    assert lines[1].endswith("complete")
    assert yahoo.asked == []


def decide(root: Path, name: str, entry: str) -> None:
    """Append one reviewed decision to a file of the metadata."""
    with (root / "metadata" / name).open("a", encoding="utf-8") as stream:
        stream.write(f"\n{entry}\n")


def test_a_revised_close_is_applied_once_its_printed_entry_is_committed(
    root: Path,
    yahoo: FakeYahoo,
    run: Run,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The two scripts together: an update logs it, ``accept_revision`` prints the entry."""

    def stored_close() -> float:
        bars = MarketDataRepository(root).load_bars("FUND")
        return float(bars.loc[bars["session_date"] == SESSIONS[-2], "close"].item())

    run("--only", "FUND")
    first = stored_close()
    revised = first + 0.1
    yahoo.closes["FUND.PA"][SESSIONS[-2]] = revised

    assert run("--only", "FUND")[0] == 0
    assert stored_close() == first  # detected, logged, not applied

    monkeypatch.setattr(accept_revision, "ROOT", root)
    for field in ("open", "high", "low", "close"):
        monkeypatch.setattr(
            sys, "argv", ["accept_revision.py", "FUND", SESSIONS[-2].isoformat(), field]
        )
        assert accept_revision.main() == 0
        decide(root, "accepted_revisions.toml", capsys.readouterr().out)

    assert run("--only", "FUND")[0] == 0
    assert stored_close() == revised


def test_a_gap_reviewed_in_the_metadata_is_not_reported_as_missing(
    root: Path, yahoo: FakeYahoo, run: Run
) -> None:
    del yahoo.closes["FUND.PA"][SESSIONS[4]]
    decide(
        root,
        "known_gaps.toml",
        f'[[gap]]\ninstrument_id = "FUND"\nsession_date = {SESSIONS[4]}\n'
        'kind = "NO_BAR_SERVED"\nhypothesis = "no trade"\nevidence = "synthetic"\n'
        "reviewed_on = 2026-03-14",
    )
    run("--only", "FUND")
    _, lines = run("--coverage", "--only", "FUND")
    assert lines[0].endswith("complete, 1 reviewed gap(s)")


def coverage(**fields: object) -> HistoryCoverage:
    """Return a coverage of FUND over the two weeks, ``fields`` replaced."""
    values: dict[str, object] = {
        "instrument_id": "FUND",
        "declared_from": SESSIONS[0],
        "declared_until": SESSIONS[-1],
        "stored_from": SESSIONS[0],
        "stored_until": SESSIONS[-1],
        "raw_fetches": 1,
        "missing_sessions": (),
        "contested_sessions": (),
    }
    return HistoryCoverage(**{**values, **fields})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("fields", "ending"),
    [
        ({}, "complete"),
        ({"missing_sessions": None}, "ends covered (inside not checked)"),
        (
            {"missing_sessions": (SESSIONS[4],), "known_gaps": (SESSIONS[4],)},
            "complete, 1 reviewed gap(s)",
        ),
        ({"contested_sessions": (SESSIONS[2],)}, "complete, 1 contested"),
        (
            {"stored_from": SESSIONS[1], "stored_until": SESSIONS[-2]},
            "MISSING before 2026-03-02 -> 2026-03-03, after 2026-03-12 -> 2026-03-13",
        ),
    ],
)
def test_a_coverage_line_tells_a_hole_from_a_reviewed_or_contested_session(
    fields: dict[str, object], ending: str
) -> None:
    assert update_market_data.coverage_line(coverage(**fields)).endswith(ending)


def test_a_report_line_counts_errors_apart_from_warnings() -> None:
    def issue(severity: Severity) -> ValidationIssue:
        return ValidationIssue("CODE", severity, "FUND", SESSIONS[0], "about it", {})

    warned = ValidationReport("FUND", [issue(Severity.WARNING)])
    refused = ValidationReport("FUND", [issue(Severity.WARNING), issue(Severity.ERROR)])
    assert update_market_data.report_line("FUND", warned).split(maxsplit=2)[1:] == [
        "written",
        "0 error(s), 1 warning(s)",
    ]
    assert update_market_data.report_line("FUND", refused).split(maxsplit=2)[1:] == [
        "REFUSED",
        "1 error(s), 1 warning(s)",
    ]


def test_the_committed_metadata_loads_and_every_source_it_names_can_be_read() -> None:
    """An instrument on a source the script has no adapter for fails on its first fetch."""
    assert isinstance(update_market_data.build_updater(update_market_data.ROOT), MarketDataUpdater)
    registry = InstrumentRegistry.from_toml(
        update_market_data.ROOT / "metadata" / "instruments.toml"
    )
    named = {source for instrument in registry.list_all() for source in instrument.sources}
    assert named <= set(update_market_data.SOURCES)
    assert named <= set(NORMALIZERS)
