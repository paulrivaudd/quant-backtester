"""Tests of the money-market share study's script: its design, its books, its report."""

from __future__ import annotations

import copy
import csv
import json
import tomllib
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from tests.scripts.test_SA16_long_history import archive  # noqa: F401

from quant_backtester.data.repository import MarketDataRepository
from quant_backtester.demo import demo_runner
from quant_backtester.research.cash_share import run_mix
from scripts import run_cash_share as script


def test_the_frozen_design_is_registered_and_says_what_was_asked() -> None:
    study = script.load_study()
    assert study["mix"] == {"shares": [0.0, 0.10, 0.20, 0.30], "rebalance_band": 0.03}
    assert study["funds"]["equity_ids"] == ["ETF_WORLD", "ETF_SP500_PEA"]
    assert study["long"]["last_month"] < date(2018, 8, 1)
    with (script.ROOT / "research" / "hypotheses.toml").open("rb") as stream:
        registered = {entry["hypothesis_id"] for entry in tomllib.load(stream)["hypothesis"]}
    assert study["hypothesis_id"] in registered


def test_shares_that_do_not_start_at_the_reference_are_refused(tmp_path: Path) -> None:
    text = script.STUDY.read_text(encoding="utf-8")
    path = tmp_path / "study.toml"
    path.write_text(text.replace("shares = [0.0, 0.10,", "shares = [0.10,"), encoding="utf-8")
    with pytest.raises(ValueError, match="start at zero"):
        script.load_study(path)


def test_the_target_of_each_share() -> None:
    study = script.load_study()
    assert script.weights_of(0.0, study) == (("ETF_WORLD", 0.5), ("ETF_SP500_PEA", 0.5))
    assert dict(script.weights_of(0.2, study)) == pytest.approx(
        {"ETF_WORLD": 0.4, "ETF_SP500_PEA": 0.4, "ETF_MONETARY_EUR": 0.2}
    )


def test_another_store_is_refused(tmp_path: Path) -> None:
    runner = demo_runner(tmp_path / "store", seed=1)
    digest = MarketDataRepository(tmp_path / "store").state().digest
    assert script.checked_store(tmp_path / "store", digest[:16]) == digest
    with pytest.raises(ValueError, match="the design names"):
        script.checked_store(tmp_path / "store", "0" * 16)
    assert script.at_cost(runner, 2.0).execution.costs.minimum_commission == 2.0


def demo_study() -> dict[str, Any]:
    """Return the frozen design on the invented market: one fund, the other as money."""
    study = copy.deepcopy(script.load_study())
    study["funds"].update(
        equity_ids=["FUND_A"],
        money_id="FUND_B",
        first_session=date(2025, 1, 2),
        last_session=date(2025, 12, 31),
    )
    study["starts"]["sessions"] = [date(2025, 7, 1)]
    return study


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[float | str, script.FundRun]]:
    """Return the ten engine runs of the study on the invented market, made once."""
    declared = demo_runner(tmp_path_factory.mktemp("demo") / "store", seed=20240101)
    runners = {"declared": declared, "stressed": script.at_cost(declared, 2.0)}
    return script.run_funds(runners, demo_study())


@pytest.fixture
def report(archive, runs) -> tuple[dict[str, Any], Any, dict[str, Any]]:  # noqa: F811
    folder, _ = archive
    study = demo_study()
    coverage = json.loads((folder / "coverage.json").read_text())
    series = script.load_long(folder, coverage, study)
    return script.study_report(runs, series, study), runs, study


def test_the_long_series_is_the_window_and_nothing_later(archive) -> None:  # noqa: F811
    folder, _ = archive
    coverage = json.loads((folder / "coverage.json").read_text())
    study = script.load_study()
    months, market, bills = script.load_long(folder, coverage, study)
    assert (months[0], months[-1], len(months)) == (date(1926, 7, 1), date(2018, 7, 1), 1105)
    assert len(market) == len(bills) == 1105 and set(bills) == {0.003}
    study["long"]["last_month"] = date(2030, 1, 1)
    with pytest.raises(ValueError, match="months of the window"):
        script.load_long(folder, coverage, study)
    altered = folder / "F-F_Research_Data_Factors.zip"
    altered.write_bytes(altered.read_bytes() + b" ")
    with pytest.raises(ValueError, match="not to the record"):
        script.load_long(folder, coverage, script.load_study())


def test_the_books_hold_their_share_and_doubled_costs_are_another_run(report) -> None:
    result, runs, _ = report
    declared, stressed = (result["funds"]["tables"][cost] for cost in script.COSTS)
    assert list(declared) == [0.0, 0.10, 0.20, 0.30]
    for share, row in declared.items():
        assert stressed[share]["costs_eur"] > row["costs_eur"] > 0.0
        assert stressed[share]["cagr"] < row["cagr"] < row["cagr_gross"]
        assert row["cagr_given_up"] == pytest.approx(declared[0.0]["cagr"] - row["cagr"])
    assert declared[0.0]["trading_days"] == 1.0
    assert set(runs["declared"]) == {0.0, 0.10, 0.20, 0.30, "money"}
    sliced = result["funds"]["starts"]["2025-07-01"][0.0]
    curve = runs["declared"][0.0].net
    part = curve[[day >= date(2025, 7, 1) for day in curve.index]]
    assert sliced["growth"] == pytest.approx(part.iloc[-1] / part.iloc[0])


def test_the_long_tables_are_the_mix(report, archive) -> None:  # noqa: F811
    result, _, study = report
    folder, _ = archive
    coverage = json.loads((folder / "coverage.json").read_text())
    _, market, bills = script.load_long(folder, coverage, study)
    book = run_mix(market, bills, 0.30, 0.03, 0.001)
    row = result["long"]["tables"]["declared"][0.30]
    growth = 1.0
    for value in book.net:
        growth *= 1.0 + value
    assert row["growth"] == pytest.approx(growth) and row["trading_days"] == book.trades
    assert result["long"]["rolling"][0.30]["windows"] == 1105 - 120 + 1
    assert set(result["long"]["regimes"]) == {regime["name"] for regime in study["regimes"]}


def test_the_hypothesis_takes_the_worse_reading_and_everything_is_written(
    report, tmp_path: Path
) -> None:
    result, runs, study = report
    order = [reading.value for reading in script.SEVERITY]
    values = [part["reading"] for part in result["readings"].values()]
    assert result["reading"] == min(values, key=order.index)
    output = tmp_path / "out"
    script.write_outputs(output, result, runs, study, "a" * 40, "b" * 64)
    text = (output / "study.md").read_text(encoding="utf-8")
    assert f"**{result['reading']}**" in text and "nan" not in text
    assert "not out of sample" in text and "none is selected" in text
    verdict = json.loads((output / "verdict.json").read_text())
    assert verdict["configurations"] == 4 and verdict["store_digest"] == "b" * 64
    with (output / "metrics.csv").open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    assert {"funds_declared", "funds_stressed", "long_declared", "long_rolling"} <= {
        row["scope"] for row in rows
    }
    header = (output / "equity.csv").read_text().splitlines()[0]
    assert header == "session_date,share_0.00,share_0.10,share_0.20,share_0.30,money"
