"""Tests of SA19's scripts: the vintages' archive, its replay, the books and the report."""

from __future__ import annotations

import json
import random
import tomllib
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from tests.scripts.test_SA16_long_history import archive  # noqa: F401

from quant_backtester.data.sources.base import ProviderUnavailable
from quant_backtester.research.sa19_unemployment import decision_months, shifted, vintage_day
from scripts import SA19_acquire_unemployment as acquisition
from scripts import SA19_run_trend_unemployment as runner

NOW = datetime(2026, 12, 31, 18, tzinfo=UTC)
FIRST, LAST = date(1961, 4, 1), date(2018, 7, 1)


def drawn_rates() -> dict[date, int]:
    """Return a slow random walk of rates, in tenths, over every month a vintage may show."""
    generator, rate, rates = random.Random(19), 55, {}
    month = date(1959, 1, 1)
    while month <= date(2018, 12, 1):
        rate = min(110, max(30, rate + generator.choice([-2, -1, -1, 0, 0, 1, 1, 2])))
        rates[month] = rate
        month = shifted(month, 1)
    return rates


def alfred(rates: dict[date, int], revision: int = 0) -> Callable[[str], str]:
    """Return a fake ALFRED: a vintage holds the months before its own.

    The vintage of the retrieval day shows every rate moved by ``revision``.
    """

    def fetch(url: str) -> str:
        query = {key: value[0] for key, value in parse_qs(urlsplit(url).query).items()}
        days = [date.fromisoformat(day) for day in query["vintage_date"].split(",")]
        start = date.fromisoformat(query["cosd"].split(",")[0])
        end = date.fromisoformat(query["coed"].split(",")[0])
        lines = ["observation_date," + ",".join(f"UNRATE_{day:%Y%m%d}" for day in days)]
        for month, rate in rates.items():
            if start <= month <= end:
                cells = [
                    f"{(rate + (revision if day == NOW.date() else 0)) / 10:.1f}"
                    if month < day.replace(day=1)
                    else ""
                    for day in days
                ]
                lines.append(f"{month}," + ",".join(cells))
        return "\n".join(lines) + "\n"

    return fetch


def acquired(folder: Path, revision: int = 0) -> dict[str, Any]:
    return acquisition.acquire(
        folder,
        acquisition.load_study(),
        fetch_text=alfred(drawn_rates(), revision),
        clock=lambda: NOW,
        pause=0.0,
    )


@pytest.fixture
def series(archive, tmp_path: Path) -> runner.StudySeries:  # noqa: F811
    folder, _ = archive
    study = runner.load_study()
    coverage = json.loads((folder / "coverage.json").read_text())
    months, market, bills = runner.load_market(folder, coverage, study)
    rates = acquired(tmp_path / "rates", revision=1)
    published, revised = runner.load_unemployment(tmp_path / "rates", rates, study)
    return runner.StudySeries(tuple(months), tuple(market), tuple(bills), published, revised)


def test_the_frozen_design_is_the_published_rule_on_its_window() -> None:
    study = runner.load_study()
    assert study["strategy"]["average_months"] == 10
    assert study["strategy"]["unemployment_average_months"] == 12
    assert study["window"] == {"first_holding_month": FIRST, "last_holding_month": LAST}
    assert study["costs"] == {"declared_rate_per_switch": 0.002, "stress_multiplier": 2.0}
    with (runner.ROOT / "research" / "hypotheses.toml").open("rb") as stream:
        registered = {entry["hypothesis_id"] for entry in tomllib.load(stream)["hypothesis"]}
    assert study["hypothesis_id"] in registered


@pytest.mark.parametrize(
    ("frozen", "other", "message"),
    [
        (runner.RULE, "OUT_WHEN_TREND_DOWN", "only rule"),
        (runner.VINTAGE, "TODAY", "only rule"),
        ("latest_observation_lag_months = 1", "latest_observation_lag_months = 0", "only lag"),
        ("undone_exits = 1", "undone_exits = 2", "one exit"),
        ('["LATEST_REVISED"]', '["FIRST_ISSUE"]', "only other basis"),
        ('family = ["MARKET_BUY_HOLD", "TREND_ONLY"]', 'family = ["TREND_ONLY"]', "family"),
    ],
)
def test_a_design_the_script_does_not_implement_is_refused(
    tmp_path: Path, frozen: str, other: str, message: str
) -> None:
    text = runner.STUDY.read_text(encoding="utf-8")
    assert frozen in text
    path = tmp_path / "study.toml"
    path.write_text(text.replace(frozen, other), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        runner.load_study(path)


def test_the_archive_holds_one_vintage_per_decision_and_says_no_rate(tmp_path: Path) -> None:
    folder = tmp_path / "rates"
    coverage = acquired(folder)
    assert coverage == json.loads((folder / "coverage.json").read_text())
    assert coverage["decisions"] == 688
    assert (coverage["first_decision_month"], coverage["last_decision_month"]) == (
        "196103",
        "201806",
    )
    kept = [day for entry in coverage["files"] for day in entry["vintages"]]
    asked = [vintage_day(month).isoformat() for month in decision_months(FIRST, LAST)]
    assert kept == [*asked, "2026-12-31"]
    assert coverage["files"][-1]["basis"] == acquisition.LATEST_REVISED
    assert set(coverage["files"][0]) == {
        "file", "basis", "url", "sha256", "retrieved_at_utc", "vintages",
    }  # fmt: skip
    with pytest.raises(FileExistsError):
        acquired(folder)


def test_the_committed_record_names_every_vintage_of_the_frozen_window() -> None:
    study = runner.load_study()
    record = json.loads((runner.ROOT / study["unemployment_inputs"]).read_text(encoding="utf-8"))
    kept = [day for entry in record["files"] for day in entry["vintages"]]
    asked = [vintage_day(month).isoformat() for month in decision_months(FIRST, LAST)]
    assert kept[:-1] == asked and record["files"][-1]["basis"] == runner.LATEST_REVISED
    assert (record["series"], record["source"]) == ("UNRATE", "ALFRED")


def test_a_vintage_without_the_month_before_leaves_no_archive(tmp_path: Path) -> None:
    rates = drawn_rates()
    del rates[date(2013, 9, 1)]
    with pytest.raises(ValueError, match="2013-10 ends at 2013-08, not 2013-09"):
        acquisition.acquire(
            tmp_path / "rates",
            acquisition.load_study(),
            fetch_text=alfred(rates),
            clock=lambda: NOW,
            pause=0.0,
        )
    assert not (tmp_path / "rates").exists()


def test_a_provider_that_is_down_is_asked_again_and_then_given_up() -> None:
    answers: list[str] = []

    def failing(times: int) -> Callable[[str], str]:
        def fetch(url: str) -> str:
            answers.append(url)
            if len(answers) <= times:
                raise ProviderUnavailable("down")
            return "body"

        return fetch

    assert acquisition.patient(failing(2), 0.0)("url") == "body" and len(answers) == 3
    answers.clear()
    with pytest.raises(ProviderUnavailable):
        acquisition.patient(failing(99), 0.0)("url")
    assert len(answers) == acquisition.ATTEMPTS


def test_altered_bytes_or_a_missing_vintage_are_refused(tmp_path: Path) -> None:
    folder, study = tmp_path / "rates", runner.load_study()
    coverage = acquired(folder)
    short = coverage | {"files": coverage["files"][1:]}
    with pytest.raises(ValueError, match="no vintage of 1961-03-31"):
        runner.load_unemployment(folder, short, study)
    with pytest.raises(ValueError, match="no revised series"):
        runner.load_unemployment(folder, coverage | {"files": coverage["files"][:-1]}, study)
    first = folder / coverage["files"][0]["file"]
    first.write_text(first.read_text().replace("1961-01-01,", "1961-01-01,9"), encoding="utf-8")
    with pytest.raises(ValueError, match="not to the record"):
        runner.load_unemployment(folder, coverage, study)


def test_the_series_stop_at_the_last_month_held(series: runner.StudySeries) -> None:
    assert series.months[0] == date(1926, 7, 1) and series.months[-1] == LAST
    assert min(series.published) == date(1961, 3, 1)
    assert max(series.published) == date(2018, 6, 1)
    rates = drawn_rates()
    # At the end of 1970-03 the latest rate is February's; the drawn revision
    # moves today's vintage by a tenth, and only that one.
    known = series.published[date(1970, 3, 1)]
    assert len(known) == 15 and known[-1] == rates[date(1970, 2, 1)]
    assert series.revised[date(1970, 3, 1)] == tuple(rate + 1 for rate in known)


def test_the_candidate_is_the_rule_applied_month_by_month(series: runner.StudySeries) -> None:
    """The script's book against a naive loop over the raw series."""
    signal = runner.candidate_signal(series, 10, 12, series.published)
    book = runner.book_of(series, signal, FIRST, LAST, 0.002)
    rates, previous, left = drawn_rates(), None, 0
    level, closes = 1.0, []
    for value in series.market:
        level *= 1 + value
        closes.append(level)
    assert len(book) == 688
    for record in book:
        position = series.months.index(record.month)
        window = closes[position - 10 : position]
        known = [rates[shifted(record.month, -back)] for back in range(2, 14)]
        out = window[-1] <= sum(window) / 10 and 12 * known[0] > sum(known)
        gross = series.risk_free[position] if out else series.market[position]
        assert record.invested == (not out)
        assert record.traded == (previous is not None and out != previous)
        assert record.net == pytest.approx(gross - 0.002 * (1 + gross) * record.traded)
        previous, left = out, left + out
    assert 0 < left < 688


def test_the_future_does_not_change_the_book(series: runner.StudySeries) -> None:
    """The look-ahead guard: other returns and other rates after a month, the same book."""
    end = date(1985, 12, 1)
    stop = series.months.index(end) + 1
    altered = runner.StudySeries(
        series.months,
        (*series.market[:stop], *(-0.5 for _ in series.market[stop:])),
        series.risk_free,
        {
            month: (rates if month < end else tuple(range(200, 215)))
            for month, rates in series.published.items()
        },
        series.revised,
    )

    def book(source: runner.StudySeries) -> list[runner.SwitchMonth]:
        signal = runner.candidate_signal(source, 10, 12, source.published)
        return runner.book_of(source, signal, FIRST, end, 0.002)

    assert book(altered) == book(series)


@pytest.mark.slow
def test_the_study_runs_and_reports_on_drawn_series(
    series: runner.StudySeries, tmp_path: Path
) -> None:
    """The whole chain: books, inference, guard, reading, report."""
    frozen = runner.load_study()
    study = frozen | {"inference": frozen["inference"] | {"draws": 200}}

    report = runner.study_report(series, study)

    assert report["months"] == 688 and report["configurations"] == 6
    declared, stressed = report["books"]["declared"], report["books"]["stressed"]
    assert declared[runner.MARKET_HELD] == stressed[runner.MARKET_HELD]
    candidate, filtered = declared[runner.CANDIDATE], declared[runner.TREND_ONLY]
    assert candidate["cagr_gross"] > candidate["cagr"] > stressed[runner.CANDIDATE]["cagr"]
    # The candidate leaves the market in a subset of the filter's months.
    assert all(row["invested"] or not row["trend_only_invested"] for row in report["positions"])
    assert candidate["share_invested"] > filtered["share_invested"]
    best = max(stay.relative for stay in report["exits"])
    undone = report["without_best_exit"]
    assert undone[runner.TREND_ONLY] == filtered
    ratio = (1 + undone[runner.CANDIDATE]["cagr"]) / (1 + candidate["cagr"])
    assert ratio ** (688 / 12) == pytest.approx(1 / (1 + best))
    order = ["NOT_SUPPORTED", "UNCERTAIN", "SUPPORTED_RETROSPECTIVE"]
    readings = [values["reading"] for values in report["readings"].values()]
    assert report["reading"] == min(readings, key=order.index)
    assert set(report["starts"]) == {f"{year}-01" for year in range(1965, 2010, 5)}
    assert set(report["regimes"]) == {regime["name"] for regime in study["regimes"]}

    output = tmp_path / "out"
    runner.write_outputs(output, report, study, "0" * 40)
    text = (output / "study.md").read_text()
    assert "**Replication, not discovery**" in text
    assert "## 1961-04 to 2018-07 (688 months), net" in text
    assert "6 configurations of the rule were run" in text
    verdict = json.loads((output / "verdict.json").read_text())
    assert verdict["reading"] == report["reading"] and verdict["readings"] == report["readings"]
    assert (output / "metrics.csv").read_text().startswith("scope,book,measure,value\n")
    assert (output / "positions.csv").read_text().count("\n") == 689
    assert (output / "exits.csv").read_text().count("\n") == len(report["exits"]) + 1
