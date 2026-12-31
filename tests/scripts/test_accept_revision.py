"""The entry printed for a detected revision, and the cases where none is."""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from quant_backtester.data.revisions import AcceptedRevisions, detect_revisions
from scripts import accept_revision

DAY = date(2026, 9, 18)
STORED = 0.1 + 0.2
"""0.30000000000000004: a value no one copies right from a rounded report."""

Run = Callable[..., tuple[int, str]]


def detected(
    new_value: float,
    *,
    old_value: float = STORED,
    source: str = "YAHOO",
    table: str = "bars",
    field: str = "close",
    hour: int = 21,
) -> pd.DataFrame:
    """Return the log rows the updater writes for one value that moved."""
    key = "session_date" if table == "bars" else "observation_date"

    def rows(value: float) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "instrument_id": ["FUND"],
                "source": [source],
                key: [DAY],
                field: [value],
                "source_fetch_id": ["first"],
            }
        )

    return detect_revisions(
        rows(old_value),
        rows(new_value),
        table=table,
        key_column=key,
        value_columns=[field],
        new_fetch_id="second",
        detected_at_utc=datetime(2026, 9, 21, hour, 0, tzinfo=UTC),
    )


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the script at an empty market data root."""
    monkeypatch.setattr(accept_revision, "ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def run(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    """Return a call of the script: its arguments in, its exit code and output out."""

    def call(*arguments: str) -> tuple[int, str]:
        monkeypatch.setattr(sys, "argv", ["accept_revision.py", *arguments])
        code = accept_revision.main()
        return code, capsys.readouterr().out

    return call


def write_log(root: Path, *frames: pd.DataFrame) -> Path:
    """Write the revision log of a store, and return its path."""
    path = root / "clean" / "revisions.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.concat(frames, ignore_index=True).to_parquet(path)
    return path


def accepts(tmp_path: Path, printed: str, old: float, new: float, **where: str) -> bool:
    """Return whether the printed entry, once committed, accepts one transition."""
    path = tmp_path / "accepted_revisions.toml"
    path.write_text(printed, encoding="utf-8")
    place = {"source": "YAHOO", "table": "bars", "field": "close", **where}
    return AcceptedRevisions.from_toml(path).is_accepted(
        "FUND", place["source"], place["table"], DAY, place["field"], old, new
    )


def test_the_printed_entry_accepts_the_detected_transition_and_no_other(
    root: Path, run: Run
) -> None:
    log = write_log(root, detected(0.7))
    before = log.read_bytes()

    code, printed = run("FUND", "2026-09-18", "close")

    assert code == 0
    assert accepts(root, printed, STORED, 0.7)
    assert not accepts(root, printed, 0.3, 0.7)  # the rounded value is another decision
    assert not accepts(root, printed, STORED, 0.8)
    assert accept_revision.PLACEHOLDER in printed
    # Printed only: the decision is written by whoever reviews it.
    assert log.read_bytes() == before
    assert not (root / "metadata").exists()


def test_a_withdrawn_value_can_be_accepted(root: Path, run: Run) -> None:
    write_log(root, detected(float("nan")))
    code, printed = run("FUND", "2026-09-18", "close")
    assert code == 0 and "new_value = nan" in printed
    assert accepts(root, printed, STORED, float("nan"))


def test_the_latest_of_several_detections_is_printed(root: Path, run: Run) -> None:
    """Whatever the order of the log; the count is a comment, so the output still loads."""
    write_log(root, detected(0.9, hour=22), detected(0.7, hour=21))
    code, printed = run("FUND", "2026-09-18", "close")
    assert code == 0
    assert printed.startswith("# 2 revisions of this field were detected; this is the latest.\n")
    assert accepts(root, printed, STORED, 0.9)
    assert not accepts(root, printed, STORED, 0.7)


def test_two_sources_need_a_choice(root: Path, run: Run) -> None:
    write_log(root, detected(0.7), detected(0.8, source="EURONEXT"))

    code, printed = run("FUND", "2026-09-18", "close")
    assert code == 1
    assert "was revised by EURONEXT, YAHOO; pick one with --source" in printed
    assert "[[revision]]" not in printed

    code, printed = run("FUND", "2026-09-18", "close", "--source", "EURONEXT")
    assert code == 0
    assert accepts(root, printed, STORED, 0.8, source="EURONEXT")
    assert not accepts(root, printed, STORED, 0.8)


def test_a_level_is_looked_up_in_its_own_table(root: Path, run: Run) -> None:
    write_log(root, detected(0.7, table="levels", field="value"))
    assert run("FUND", "2026-09-18", "value")[0] == 1
    code, printed = run("FUND", "2026-09-18", "value", "--table", "levels")
    assert code == 0
    assert accepts(root, printed, STORED, 0.7, table="levels", field="value")


@pytest.mark.parametrize(
    "arguments",
    [
        ("OTHER", "2026-09-18", "close"),
        ("FUND", "2026-09-17", "close"),
        ("FUND", "2026-09-18", "open"),
        ("FUND", "2026-09-18", "close", "--source", "EURONEXT"),
    ],
)
def test_a_revision_never_detected_has_no_entry(
    root: Path, run: Run, arguments: tuple[str, ...]
) -> None:
    write_log(root, detected(0.7))
    code, printed = run(*arguments)
    assert code == 1
    assert "was ever detected" in printed and "[[revision]]" not in printed


def test_a_store_without_a_log_is_said_so(root: Path, run: Run) -> None:
    code, printed = run("FUND", "2026-09-18", "close")
    assert code == 1
    assert printed == f"No revision log at {root / 'clean' / 'revisions.parquet'}\n"


def test_a_date_that_is_not_one_is_a_usage_error(root: Path, run: Run) -> None:
    with pytest.raises(SystemExit) as stopped:
        run("FUND", "18/09/2026", "close")
    assert stopped.value.code == 2
