"""Run SA19's study exactly as ``research/SA19/trend_unemployment.toml`` froze it.

Run from the repository root, on the archives ``scripts/SA16_acquire_long_history.py``
and ``scripts/SA19_acquire_unemployment.py`` wrote::

    uv run python scripts/SA19_run_trend_unemployment.py

It refuses to run unless the checkout is committed (generated output apart)
and every archived file it reads hashes to a committed coverage record:
``research/SA16/long_history_inputs.json`` for the French factor file,
``research/SA19/unemployment_inputs.json`` for the unemployment vintages. It
performs no network I/O.

The candidate holds the US stock market except over a month when, at the end of
the month before, its trend was down and unemployment, as published then, was
up; the one-month Treasury bill then. The two references are the market held
throughout and the same trend filter without unemployment. Declared and
doubled costs.

The reading is the frozen one: SA16's criterion against each reference, a
paired stationary bootstrap of the Sharpe difference with Holm over the two,
and the criterion again with the candidate's most profitable exit undone. The
hypothesis takes the worse of the two readings. Everything else is reported
and decides nothing.

Outputs, under ``results/SA19/trend_unemployment/``: ``study.md``,
``verdict.json``, ``metrics.csv``, ``positions.csv`` and ``exits.csv``.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from SA16_run_long_history import checked_source, compare, measures, num, pct  # noqa: E402
from SA18_run_trend_long_history import candidate_measures  # noqa: E402

from quant_backtester.analytics.uncertainty import holm_adjusted  # noqa: E402
from quant_backtester.data.sources.ken_french import KenFrenchDataset  # noqa: E402
from quant_backtester.research.archive_replay import (  # noqa: E402
    checked_bytes,
    record_month,
    replay_french,
)
from quant_backtester.research.sa16_long_history import Reading, beats, reading  # noqa: E402
from quant_backtester.research.sa18_trend import (  # noqa: E402
    SwitchMonth,
    above_average,
    levels,
    run_switch_book,
)
from quant_backtester.research.sa19_unemployment import (  # noqa: E402
    Exit,
    decision_months,
    exits,
    guarded_reading,
    hold_market,
    known_rates,
    parse_vintages,
    shifted,
    unemployment_up,
    vintage_day,
    without_best_exit,
    worse_reading,
)

STUDY = ROOT / "research" / "SA19" / "trend_unemployment.toml"
OUTPUT = ROOT / "results" / "SA19" / "trend_unemployment"
CANDIDATE = "SA19_TREND_UNEMPLOYMENT"
MARKET_HELD = "MARKET_BUY_HOLD"
TREND_ONLY = "TREND_ONLY"
BOOKS = (CANDIDATE, MARKET_HELD, TREND_ONLY)
COSTS = ("declared", "stressed")
RULE = "OUT_WHEN_TREND_DOWN_AND_UNEMPLOYMENT_UP"
VINTAGE = "LAST_CALENDAR_DAY_OF_DECISION_MONTH"
AS_PUBLISHED = "AS_PUBLISHED"
LATEST_REVISED = "LATEST_REVISED"


@dataclass(frozen=True, slots=True)
class StudySeries:
    """The series of the study.

    Attributes
    ----------
    months : tuple[date, ...]
        First days of consecutive months, from the first of the French factor
        file to the last month held. Nothing later is kept.
    market : tuple[float, ...]
        Total return of the US stock market over each month, as a fraction.
    risk_free : tuple[float, ...]
        One-month Treasury bill return of each month.
    published : Mapping[date, tuple[int, ...]]
        Per decision month *t*, the unemployment rates known on its last day,
        in tenths of a percent, oldest first; the latest is month *t-1*.
    revised : Mapping[date, tuple[int, ...]]
        The same months read in today's vintage: look-ahead, for one
        sensitivity.
    """

    months: tuple[date, ...]
    market: tuple[float, ...]
    risk_free: tuple[float, ...]
    published: Mapping[date, tuple[int, ...]]
    revised: Mapping[date, tuple[int, ...]]

    def span(self, first: date, last: date) -> slice:
        """Return the slice of the months from ``first`` to ``last``, inclusive."""
        return slice(self.months.index(first), self.months.index(last) + 1)


def load_study(path: Path = STUDY) -> dict[str, Any]:
    """Return the frozen study configuration, refused if it says what is not written here."""
    with path.open("rb") as stream:
        study = tomllib.load(stream)
    strategy = study["strategy"]
    if strategy["rule"] != RULE or strategy["vintage"] != VINTAGE:
        raise ValueError(f"the only rule written is {RULE} on {VINTAGE}")
    if strategy["latest_observation_lag_months"] != 1:
        raise ValueError("the only lag written is one month")
    if study["concentration"]["undone_exits"] != 1:
        raise ValueError("the only guard written undoes one exit")
    if set(study["sensitivities"]["unemployment_basis"]) != {LATEST_REVISED}:
        raise ValueError(f"the only other basis written is {LATEST_REVISED}")
    if study["inference"]["family"] != [MARKET_HELD, TREND_ONLY]:
        raise ValueError("the family is the two references")
    return study


def load_market(
    archive: Path, coverage: Sequence[Mapping[str, Any]], study: Mapping[str, Any]
) -> tuple[list[date], list[float], list[float]]:
    """Replay the French factor file: months, market total returns and bill returns.

    Raises
    ------
    ValueError
        If the file's bytes are not the recorded ones, or a month up to the
        last one held has no value.
    """
    recorded = {entry["file"]: entry for entry in coverage}
    dataset = KenFrenchDataset[study["series"]["market_dataset"]]
    table = replay_french(archive, recorded, dataset)
    rows = dict(zip(table.months, table.values, strict=True))
    parts = [table.columns.index(name) for name in study["series"]["market_columns"]]
    bill = table.columns.index(study["series"]["bill_column"])
    months: list[date] = []
    market: list[float] = []
    risk_free: list[float] = []
    month = record_month(recorded[f"{dataset.value}.zip"]["first_month"])
    while month <= study["window"]["last_holding_month"]:
        row = rows.get(month)
        cells = [None] if row is None else [row[index] for index in (*parts, bill)]
        values = [value for value in cells if value is not None]
        if row is None or len(values) != len(cells):
            raise ValueError(f"the market has no value for {month:%Y-%m}")
        months.append(month)
        market.append(sum(values[:-1]))
        risk_free.append(values[-1])
        month = shifted(month, 1)
    return months, market, risk_free


def load_unemployment(
    archive: Path, coverage: Mapping[str, Any], study: Mapping[str, Any]
) -> tuple[dict[date, tuple[int, ...]], dict[date, tuple[int, ...]]]:
    """Replay the vintages: the rates known at each decision, as published and as revised.

    Raises
    ------
    ValueError
        If a file's bytes are not the recorded ones, a decision has no
        vintage, or a vintage does not hold what its decision reads.
    """
    recorded = {entry["file"]: entry for entry in coverage["files"]}
    series, window = study["series"]["unemployment_series"], study["window"]
    count = max(
        study["strategy"]["unemployment_average_months"],
        *study["sensitivities"]["unemployment_average_months"],
    )
    vintages: dict[date, dict[date, int]] = {}
    latest: dict[date, int] | None = None
    for name, entry in recorded.items():
        days = [date.fromisoformat(day) for day in entry["vintages"]]
        parsed = parse_vintages(
            checked_bytes(archive, recorded, name).decode("utf-8"), series, days
        )
        if entry["basis"] == LATEST_REVISED:
            latest = parsed[days[0]]
        elif entry["basis"] == AS_PUBLISHED:
            vintages.update(parsed)
        else:
            raise ValueError(f"{name}: unknown basis {entry['basis']!r}")
    if latest is None:
        raise ValueError("the archive holds no revised series")
    published, revised = {}, {}
    for month in decision_months(window["first_holding_month"], window["last_holding_month"]):
        day = vintage_day(month)
        if day not in vintages:
            raise ValueError(f"the archive holds no vintage of {day}")
        published[month] = known_rates(vintages[day], month, count)
        before = {when: rate for when, rate in latest.items() if when < month}
        revised[month] = known_rates(before, month, count)
    return published, revised


def trend_signal(series: StudySeries, average_months: int) -> list[bool | None]:
    """Return, per month, whether the market ended it above its trailing average."""
    return above_average(levels(series.market), average_months)


def candidate_signal(
    series: StudySeries,
    average_months: int,
    unemployment_average_months: int,
    rates: Mapping[date, tuple[int, ...]],
) -> list[bool | None]:
    """Return, per month, whether the market is held over the next one.

    ``None`` at the months before the first decision and after the last: they
    have no vintage, and no book of the study reads them.
    """
    trend = trend_signal(series, average_months)
    return [
        hold_market(up, unemployment_up(rates[month], unemployment_average_months))
        if month in rates
        else None
        for month, up in zip(series.months, trend, strict=True)
    ]


def book_of(
    series: StudySeries, signal: Sequence[bool | None], first: date, last: date, rate: float
) -> list[SwitchMonth]:
    """Hold the market or the bill over a run of months, by one signal."""
    return run_switch_book(
        series.months, series.market, series.risk_free, signal, first, last, rate
    )


def study_report(series: StudySeries, study: Mapping[str, Any]) -> dict[str, Any]:
    """Run the frozen design and everything it says is reported beside it."""
    periods = study["series"]["periods_per_year"]
    inference, strategy = study["inference"], study["strategy"]
    first = study["window"]["first_holding_month"]
    last = study["window"]["last_holding_month"]
    trend_months = strategy["average_months"]
    rate_months = strategy["unemployment_average_months"]
    rate = study["costs"]["declared_rate_per_switch"]
    rates = {"declared": rate, "stressed": rate * study["costs"]["stress_multiplier"]}
    tolerance = inference["max_drawdown_tolerance"]
    span = series.span(first, last)
    free, held = list(series.risk_free[span]), list(series.market[span])
    signals = {
        CANDIDATE: candidate_signal(series, trend_months, rate_months, series.published),
        TREND_ONLY: trend_signal(series, trend_months),
    }

    def table_at(
        start: date, cost: float, candidate: Sequence[bool | None]
    ) -> dict[str, dict[str, float | None]]:
        part = series.span(start, last)
        bills = list(series.risk_free[part])
        return {
            CANDIDATE: candidate_measures(
                book_of(series, candidate, start, last, cost), bills, periods
            ),
            MARKET_HELD: measures(list(series.market[part]), bills, periods),
            TREND_ONLY: candidate_measures(
                book_of(series, signals[TREND_ONLY], start, last, cost), bills, periods
            ),
        }

    tables = {cost: table_at(first, rates[cost], signals[CANDIDATE]) for cost in COSTS}
    books = {name: book_of(series, signal, first, last, rate) for name, signal in signals.items()}
    nets = {name: [record.net for record in book] for name, book in books.items()}
    nets[MARKET_HELD] = held
    stays = exits(books[CANDIDATE], held, rate)
    undone = table_at(first, rate, without_best_exit(series.months, signals[CANDIDATE], stays))

    family = list(inference["family"])
    blocks = [inference["mean_block_months"], *inference["sensitivity_mean_block_months"]]
    tests = {
        name: {
            f"block{block}": compare(nets[CANDIDATE], nets[name], free, inference, block, periods)
            for block in blocks
        }
        for name in family
    }
    primary = f"block{inference['mean_block_months']}"
    holm = holm_adjusted({name: tests[name][primary]["p_value"] for name in family})
    readings: dict[str, dict[str, Any]] = {}
    verdicts: list[Reading] = []
    for name in family:
        at = {cost: beats(tables[cost][CANDIDATE], tables[cost][name], tolerance) for cost in COSTS}
        without = beats(undone[CANDIDATE], undone[name], tolerance)
        verdict = guarded_reading(
            reading(at["declared"], at["stressed"], holm[name], inference["alpha"]), without
        )
        verdicts.append(verdict)
        readings[name] = {
            "beats_declared": at["declared"],
            "beats_stressed": at["stressed"],
            "beats_without_best_exit": without,
            "sharpe_difference": tests[name][primary]["estimate"],
            "holm_p": holm[name],
            "reading": verdict.value,
        }

    regimes = {}
    for regime in study["regimes"]:
        low = series.months.index(regime["first"]) - span.start
        high = series.months.index(regime["last"]) - span.start + 1
        regimes[regime["name"]] = {
            name: measures(nets[name][low:high], free[low:high], periods) for name in BOOKS
        }

    def variant(signal: Sequence[bool | None]) -> dict[str, float | None]:
        return candidate_measures(book_of(series, signal, first, last, rate), free, periods)

    listed = study["sensitivities"]
    sensitivities = {
        f"average_months={other}": variant(
            candidate_signal(series, other, rate_months, series.published)
        )
        for other in listed["average_months"]
    }
    for other in listed["unemployment_average_months"]:
        sensitivities[f"unemployment_average_months={other}"] = variant(
            candidate_signal(series, trend_months, other, series.published)
        )
    sensitivities[f"unemployment_basis={LATEST_REVISED}"] = variant(
        candidate_signal(series, trend_months, rate_months, series.revised)
    )
    starts = {}
    for start in listed["start_months"]:
        table = table_at(start, rate, signals[CANDIDATE])
        starts[f"{start:%Y-%m}"] = {
            "books": table,
            "beats": {name: beats(table[CANDIDATE], table[name], tolerance) for name in family},
        }
    return {
        "hypothesis_id": study["hypothesis_id"],
        "window": [first, last],
        "months": len(free),
        "configurations": 1 + len(sensitivities),
        "reading": worse_reading(verdicts).value,
        "readings": readings,
        "books": tables,
        "without_best_exit": undone,
        "exits": stays,
        "trend_only_exits": len(exits(books[TREND_ONLY], held, rate)),
        "tests": tests,
        "holm": holm,
        "regimes": regimes,
        "sensitivities": sensitivities,
        "starts": starts,
        "positions": [
            {
                "month": record.month,
                "invested": record.invested,
                "traded": record.traded,
                "trend_only_invested": other.invested,
            }
            for record, other in zip(books[CANDIDATE], books[TREND_ONLY], strict=True)
        ],
    }


def _rows(table: Mapping[str, Mapping[str, float | None]]) -> list[str]:
    return [
        f"| {name} | {pct(values['cagr'])} | {pct(values['volatility'])} | "
        f"{num(values['sharpe'])} | {pct(values['max_drawdown'])} |"
        for name, values in table.items()
    ]


BOOK_HEADER = ("| Book | CAGR | Volatility | Sharpe | Max drawdown |", "| --- |" + " ---: |" * 4)


def markdown(report: Mapping[str, Any], study: Mapping[str, Any], commit: str) -> str:
    """Return the factual report of the run."""
    declared, stressed = report["books"]["declared"], report["books"]["stressed"]
    first, last = report["window"]
    inference, strategy = study["inference"], study["strategy"]
    one, filtered = declared[CANDIDATE], declared[TREND_ONLY]
    lines = [
        "# SA19: a trend filter that waits for unemployment to rise (retrospective)",
        "",
        f"Hypothesis `{report['hypothesis_id']}`: **{report['reading']}**, the worse of its two "
        "readings below. Frozen in "
        "[research/SA19/trend_unemployment.md](../../../research/SA19/trend_unemployment.md) and "
        "[trend_unemployment.toml](../../../research/SA19/trend_unemployment.toml) before the "
        "unemployment vintages were acquired and before any signal or return of the rule was "
        f"computed. Generated by `scripts/SA19_run_trend_unemployment.py` at `{commit[:7]}`.",
        "",
        "**Replication, not discovery**: a published rule, whose author chose unemployment among "
        "seven inputs on data that contain almost all of this window. Research series in US "
        "dollars, not PEA funds.",
        "",
        f"Rule: the US stock market is held, except over a month when, at the end of the month "
        f"before, its total-return level was not strictly above the average of its last "
        f"{strategy['average_months']} month-end levels and the unemployment rate, as published "
        f"then, was strictly above the average of its last "
        f"{strategy['unemployment_average_months']} observations; the one-month Treasury bill "
        "then.",
        "",
        f"## {first:%Y-%m} to {last:%Y-%m} ({report['months']} months), net",
        "",
        "| Book | Net CAGR | Gross CAGR | Volatility | Net Sharpe | Max drawdown "
        "| Net CAGR x2 | Net Sharpe x2 |",
        "| --- |" + " ---: |" * 7,
    ]
    for name in BOOKS:
        row, two = declared[name], stressed[name]
        lines.append(
            f"| {name} | {pct(row['cagr'])} | {pct(row.get('cagr_gross', row['cagr']))} | "
            f"{pct(row['volatility'])} | {num(row['sharpe'])} | {pct(row['max_drawdown'])} | "
            f"{pct(two['cagr'])} | {num(two['sharpe'])} |"
        )
    main = f"block{inference['mean_block_months']}"
    others = [f"block{block}" for block in inference["sensitivity_mean_block_months"]]
    lines += [
        "",
        f"The candidate held the market in {pct(one['share_invested'])} of months, left it "
        f"{len(report['exits'])} times and switched {one['switches']:.0f} times. The trend filter "
        f"alone: {pct(filtered['share_invested'])}, {report['trend_only_exits']} and "
        f"{filtered['switches']:.0f}.",
        "",
        "## Candidate against each reference (paired stationary bootstrap, Sharpe difference)",
        "",
        f"| Against | Sharpe diff | {inference['level'] * 100:g} % interval | p | Holm p | "
        + "".join(f"{key} interval | " for key in others)
        + "Beats | Beats x2 | Beats without best exit | Reading |",
        "| --- | ---: | --- | ---: | ---: | " + "--- | " * (len(others) + 4),
    ]
    for name, values in report["readings"].items():
        test = report["tests"][name]
        intervals = "".join(
            f"[{num(test[key]['low'], 3)}, {num(test[key]['high'], 3)}] | " for key in others
        )
        lines.append(
            f"| {name} | {num(test[main]['estimate'], 3)} | "
            f"[{num(test[main]['low'], 3)}, {num(test[main]['high'], 3)}] | "
            f"{num(test[main]['p_value'], 3)} | {num(values['holm_p'], 3)} | {intervals}"
            f"{values['beats_declared']} | {values['beats_stressed']} | "
            f"{values['beats_without_best_exit']} | **{values['reading']}** |"
        )
    lines += [
        "",
        '"Beats" is SA16\'s criterion: net CAGR and net Sharpe both higher, maximum drawdown at '
        "most 2 points deeper.",
        "",
        "## Every exit",
        "",
        "What the stay in bills brought against holding the market through it, net of its "
        "switches.",
        "",
        "| First month out | Last month out | Against the market |",
        "| --- | --- | ---: |",
    ]
    stays: Sequence[Exit] = report["exits"]
    lines += [
        f"| {stay.first:%Y-%m} | {stay.last:%Y-%m} | {pct(stay.relative)} |" for stay in stays
    ]
    lines += [
        "",
        "With the most profitable one undone, at declared costs:",
        "",
        *BOOK_HEADER,
        *_rows(report["without_best_exit"]),
        "",
        "## Regimes (declared costs, descriptive)",
        "",
    ]
    for regime, table in report["regimes"].items():
        lines += [f"**{regime}**", "", *BOOK_HEADER, *_rows(table), ""]
    lines += [
        "## Sensitivities of the candidate (declared costs, decide nothing)",
        "",
        f"{report['configurations']} configurations of the rule were run, the frozen one included.",
        "",
        "| Variant | CAGR | Volatility | Sharpe | Max drawdown | Invested | Switches |",
        "| --- |" + " ---: |" * 6,
    ]
    for name, values in {"frozen design": one, **report["sensitivities"]}.items():
        lines.append(
            f"| {name} | {pct(values['cagr'])} | {pct(values['volatility'])} | "
            f"{num(values['sharpe'])} | {pct(values['max_drawdown'])} | "
            f"{pct(values['share_invested'])} | {values['switches']:.0f} |"
        )
    lines += [
        "",
        f"## Later starts, to {last:%Y-%m} (declared costs, decide nothing)",
        "",
        "| First month | Candidate CAGR | Sharpe | Market CAGR | Sharpe | Trend only CAGR "
        "| Sharpe | Beats the market | Beats trend only |",
        "| --- |" + " ---: |" * 6 + " --- | --- |",
    ]
    for start, values in report["starts"].items():
        cells = "".join(
            f"{pct(values['books'][name]['cagr'])} | {num(values['books'][name]['sharpe'])} | "
            for name in BOOKS
        )
        lines.append(
            f"| {start} | {cells}{values['beats'][MARKET_HELD]} | {values['beats'][TREND_ONLY]} |"
        )
    return "\n".join([*lines, ""])


def write_outputs(
    output: Path, report: Mapping[str, Any], study: Mapping[str, Any], commit: str
) -> None:
    """Write the report, the verdict, the measures, the positions and the exits."""
    output.mkdir(parents=True, exist_ok=True)
    (output / "study.md").write_text(markdown(report, study, commit), encoding="utf-8")
    verdict = {
        key: report[key]
        for key in ("hypothesis_id", "reading", "window", "months", "configurations", "readings")
    } | {"commit": commit, "holm": report["holm"], "tests": report["tests"]}
    (output / "verdict.json").write_text(
        json.dumps(verdict, indent=2, allow_nan=False, default=str) + "\n", encoding="utf-8"
    )

    def rows(name: str, header: Sequence[str], body: Sequence[Sequence[Any]]) -> None:
        with (output / name).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(body)

    scopes: list[tuple[str, Mapping[str, Mapping[str, float | None]]]] = [
        ("declared", report["books"]["declared"]),
        ("stressed", report["books"]["stressed"]),
        ("without_best_exit", report["without_best_exit"]),
        ("sensitivities", report["sensitivities"]),
    ]
    scopes += [(f"regime_{name}", table) for name, table in report["regimes"].items()]
    scopes += [(f"start_{start}", values["books"]) for start, values in report["starts"].items()]
    rows(
        "metrics.csv",
        ["scope", "book", "measure", "value"],
        [
            [scope, book, measure, "" if value is None else repr(value)]
            for scope, table in scopes
            for book, values in table.items()
            for measure, value in values.items()
        ],
    )
    header = ["month", "invested", "traded", "trend_only_invested"]
    rows("positions.csv", header, [[row[key] for key in header] for row in report["positions"]])
    rows(
        "exits.csv",
        ["first_month", "last_month", "relative_to_market"],
        [[stay.first, stay.last, repr(stay.relative)] for stay in report["exits"]],
    )


def main(arguments: list[str] | None = None) -> int:
    """Check the frozen inputs, run the study once, then report."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parsed = parser.parse_args(arguments)
    output = parsed.output if parsed.output.is_absolute() else ROOT / parsed.output
    study = load_study()
    commit = checked_source(output)
    market = json.loads((ROOT / study["inputs"]).read_text(encoding="utf-8"))
    rates = json.loads((ROOT / study["unemployment_inputs"]).read_text(encoding="utf-8"))
    months, returns, bills = load_market(ROOT / study["archive"], market, study)
    published, revised = load_unemployment(ROOT / "runs" / rates["archive"], rates, study)
    series = StudySeries(tuple(months), tuple(returns), tuple(bills), published, revised)
    report = study_report(series, study)
    write_outputs(output, report, study, commit)
    for name, values in report["readings"].items():
        print(f"{name}: {values['reading']}", flush=True)
    print(f"hypothesis: {report['reading']}", flush=True)
    print(f"report: {output / 'study.md'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
