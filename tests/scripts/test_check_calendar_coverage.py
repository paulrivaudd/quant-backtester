"""The warning that a calendar is about to run out, on a clock the test sets."""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

import pytest

from scripts import check_calendar_coverage

TODAY = date(2026, 12, 31)

Run = Callable[..., tuple[int, list[str]]]


class FrozenDatetime(datetime):
    """A ``datetime`` whose ``now`` is always noon of :data:`TODAY`."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> FrozenDatetime:
        """Return noon of the fixed day."""
        return cls(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=tz)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the script at an empty folder and a fixed day."""
    monkeypatch.setattr(check_calendar_coverage, "CALENDARS_DIR", tmp_path)
    monkeypatch.setattr(check_calendar_coverage, "datetime", FrozenDatetime)
    return tmp_path


@pytest.fixture
def run(folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    """Return a call of the script: its arguments in, its exit code and lines out."""

    def call(*arguments: str) -> tuple[int, list[str]]:
        monkeypatch.setattr(sys, "argv", ["check_calendar_coverage.py", *arguments])
        code = check_calendar_coverage.main()
        return code, capsys.readouterr().out.splitlines()

    return call


def write_calendar(folder: Path, calendar_id: str, days_left: int) -> None:
    """Write a calendar covered until ``days_left`` days after the fixed day."""
    until = TODAY + timedelta(days=days_left)
    (folder / f"{calendar_id}.toml").write_text(
        f'calendar_id = "{calendar_id}"\n'
        'timezone = "Europe/Paris"\n'
        'regular_open = "09:00:00"\n'
        'regular_close = "17:30:00"\n'
        "covered_from = 2026-01-01\n"
        f"covered_until = {until.isoformat()}\n"
        "holidays = []\n"
        "[early_closes]\n",
        encoding="utf-8",
    )


def test_the_default_margin_is_met_on_its_last_day_and_missed_the_day_after(
    folder: Path, run: Run
) -> None:
    write_calendar(folder, "XPAR", 90)
    code, lines = run()
    assert code == 0
    assert lines == ["XPAR   covered until 2027-03-31     90d  OK"]

    write_calendar(folder, "XPAR", 89)
    code, lines = run()
    assert code == 1
    assert lines[0].endswith("89d  EXTEND")
    assert "scripts/generate_calendars.py" in lines[-1]


def test_one_short_calendar_fails_the_check_and_every_one_is_listed(folder: Path, run: Run) -> None:
    write_calendar(folder, "XNYS", 10)
    write_calendar(folder, "XPAR", 400)
    code, lines = run()
    assert code == 1
    assert [line.split()[-1] for line in lines[:2]] == ["EXTEND", "OK"]


def test_the_margin_is_an_argument(folder: Path, run: Run) -> None:
    write_calendar(folder, "XPAR", 10)
    assert run("--days", "10")[0] == 0
    assert run("--days", "11")[0] == 1


def test_a_calendar_that_already_ended_is_short_whatever_the_margin(folder: Path, run: Run) -> None:
    write_calendar(folder, "XPAR", -1)
    code, lines = run("--days", "0")
    assert code == 1 and lines[0].endswith("-1d  EXTEND")


def test_a_folder_without_a_calendar_is_an_error_not_a_pass(run: Run) -> None:
    with pytest.raises(ValueError, match="no calendar"):
        run()
