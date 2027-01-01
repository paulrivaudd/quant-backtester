"""Cost a fixed money-market share beside CW8 and ESE, as ``research/cash_share/`` froze it.

Run once, from the repository root, on the machine that holds SA16's store and
its long-history archive::

    uv run python scripts/run_cash_share.py --store PATH/runs/sa16_store \
        --archive PATH/runs/sa16_long_inputs_20261114

Both paths default to ``runs/`` of this checkout. It refuses to run unless the
checkout is committed (generated output apart), the store's digest begins as
the design says and the French factor file hashes to its committed record. It
only reads them, and performs no network I/O.

Four books are held at 0, 10, 20 and 30% of money market, the rest in equal
halves of the World and S&P 500 funds, by the project's engine; and the same
shares of Treasury bills beside the US market, month by month from 1926.
Declared and doubled costs are two real runs. No share is selected.

Outputs, under ``results/cash_share/``: ``study.md``, ``verdict.json``,
``metrics.csv`` and ``equity.csv`` (the funds' net values at declared costs).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from statistics import median
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from run_etf_strategies_comparison import (  # noqa: E402
    ANALYTICS,
    EXECUTION,
    INITIAL_CASH,
    sessions_of,
)
from SA16_run_long_history import checked_source  # noqa: E402

from quant_backtester.analytics.curves import Book, elapsed_years  # noqa: E402
from quant_backtester.backtest.runner import StrategyRunner  # noqa: E402
from quant_backtester.backtest.schedule import EverySession  # noqa: E402
from quant_backtester.data.calendars import CalendarRegistry  # noqa: E402
from quant_backtester.data.instruments import InstrumentRegistry  # noqa: E402
from quant_backtester.data.reader import MarketDataReader  # noqa: E402
from quant_backtester.data.repository import MarketDataRepository  # noqa: E402
from quant_backtester.data.sources.ken_french import KenFrenchDataset  # noqa: E402
from quant_backtester.provenance import git_source_state  # noqa: E402
from quant_backtester.research.archive_replay import replay_french  # noqa: E402
from quant_backtester.research.cash_share import (  # noqa: E402
    cash_share_reading,
    curve_measures,
    holds,
    monthly_curve,
    rolling_costs,
    run_mix,
    scaled_drawdown,
)
from quant_backtester.research.references import BuyAndHold, FixedWeights  # noqa: E402
from quant_backtester.research.sa16_long_history import Reading  # noqa: E402

STUDY = ROOT / "research" / "cash_share" / "cash_share.toml"
OUTPUT = ROOT / "results" / "cash_share"
COSTS = ("declared", "stressed")
SEVERITY = (Reading.NOT_SUPPORTED, Reading.UNCERTAIN, Reading.SUPPORTED_RETROSPECTIVE)
Row = dict[str, float | str | None]
Table = dict[float, Row]


@dataclass(frozen=True, slots=True)
class FundRun:
    """One engine run of a book: its net and gross values, its costs and trading days."""

    net: pd.Series  # type: ignore[type-arg]
    gross: pd.Series  # type: ignore[type-arg]
    costs: float
    trading_days: int
    rejects: int


def load_study(path: Path = STUDY) -> dict[str, Any]:
    """Return the frozen design, refused if it says what is not written here."""
    with path.open("rb") as stream:
        study = tomllib.load(stream)
    shares = study["mix"]["shares"]
    if shares[0] != 0.0 or sorted(set(shares)) != shares:
        raise ValueError("the shares start at zero, the reference, and rise")
    return study


def weights_of(share: float, study: Mapping[str, Any]) -> tuple[tuple[str, float], ...]:
    """Return the target of a book: equities in equal parts, then the money market."""
    equities = study["funds"]["equity_ids"]
    weights = [(name, (1.0 - share) / len(equities)) for name in equities]
    return (*weights, *([(study["funds"]["money_id"], share)] if share > 0.0 else []))


def build_runner(store: Path) -> StrategyRunner:
    """Wire the project's runner on a store, at the declared costs."""
    calendars = CalendarRegistry.from_directory(store / "metadata" / "calendars")
    return StrategyRunner(
        reader=MarketDataReader(
            repository=MarketDataRepository(store),
            instruments=InstrumentRegistry.from_toml(store / "metadata" / "instruments.toml"),
            calendars=calendars,
            reference_calendar_id="XPAR",
        ),
        calendars=calendars,
        reference_calendar_id="XPAR",
        base_currency="EUR",
        analytics=ANALYTICS,
        execution=EXECUTION,
        initial_cash=INITIAL_CASH,
        schedule=EverySession(),
        source=git_source_state(ROOT),
        lockfile=ROOT / "uv.lock",
    )


def at_cost(runner: StrategyRunner, multiplier: float) -> StrategyRunner:
    """Return the same runner with every cost of its execution multiplied."""
    costs = runner.execution.costs
    scaled = replace(
        costs,
        commission_rate=costs.commission_rate * multiplier,
        minimum_commission=costs.minimum_commission * multiplier,
        half_spread_rate=costs.half_spread_rate * multiplier,
        slippage_rate=costs.slippage_rate * multiplier,
    )
    return replace(runner, execution=replace(runner.execution, costs=scaled))


def checked_store(store: Path, prefix: str) -> str:
    """Return the store's digest, refused unless it begins as the design says."""
    digest = MarketDataRepository(store).state().digest
    if not digest.startswith(prefix):
        raise ValueError(f"{store} hashes to {digest[:16]}, the design names {prefix}")
    return digest


def run_funds(
    runners: Mapping[str, StrategyRunner], study: Mapping[str, Any]
) -> dict[str, dict[float | str, FundRun]]:
    """Run every share, and the money-market fund held alone, at each cost level."""
    funds = study["funds"]
    universe = (*funds["equity_ids"], funds["money_id"])
    books: dict[float | str, FixedWeights | BuyAndHold] = {
        share: FixedWeights(
            weights_of(share, study), study["mix"]["rebalance_band"], f"cash_share_{share:.2f}"
        )
        for share in study["mix"]["shares"]
    }
    books["money"] = BuyAndHold((funds["money_id"],))
    runs: dict[str, dict[float | str, FundRun]] = {}
    for cost, runner in runners.items():
        runs[cost] = {}
        for name, strategy in books.items():
            print(f"funds, {cost} costs: {name}", flush=True)
            result = runner.run(strategy, universe, funds["first_session"], funds["last_session"])
            fills = result.fills()
            runs[cost][name] = FundRun(
                result.equity(),
                result.equity(Book.GROSS),
                float(result.backtest.total_cost),
                len(set(fills["session_date"].tolist())) if len(fills) else 0,
                len(result.rejects()),
            )
    return runs


def with_gaps(table: Table) -> Table:
    """Add to each row the return given up and the drawdown the formula expects."""
    base = table[0.0]
    for share, row in table.items():
        row["cagr_given_up"] = number(base, "cagr") - number(row, "cagr")
        row["formula_drawdown"] = scaled_drawdown(number(base, "max_drawdown"), share)
    return table


def fund_table(
    runs: Mapping[float | str, FundRun], study: Mapping[str, Any], first: date | None = None
) -> Table:
    """Measure the funds' books, from the session ``first`` on when it is given."""
    periods = study["funds"]["sessions_per_year"]

    def cut(curve: pd.Series) -> pd.Series:  # type: ignore[type-arg]
        return curve if first is None else curve.iloc[sessions_of(curve).index(first) :]

    money = cut(runs["money"].net)
    table: Table = {}
    for share in study["mix"]["shares"]:
        run = runs[share]
        net, gross = cut(run.net), cut(run.gross)
        years = elapsed_years(net.index)
        row: Row = dict(curve_measures(net, money, periods, years))
        row["cagr_gross"] = (float(gross.iloc[-1]) / float(gross.iloc[0])) ** (1.0 / years) - 1.0
        if first is None:
            row["costs_eur"] = run.costs
            row["trading_days"] = float(run.trading_days)
            row["rejects"] = float(run.rejects)
        table[share] = row
    return with_gaps(table)


def load_long(
    archive: Path, coverage: Sequence[Mapping[str, Any]], study: Mapping[str, Any]
) -> tuple[list[date], list[float], list[float]]:
    """Replay the French factor file: months, market total returns and bill returns.

    Raises
    ------
    ValueError
        If the bytes are not the recorded ones, or a month of the window is
        missing, out of order or without a value.
    """
    design = study["long"]
    recorded = {entry["file"]: entry for entry in coverage}
    table = replay_french(archive, recorded, KenFrenchDataset.FACTORS)
    parts = [table.columns.index(name) for name in design["market_columns"]]
    bill = table.columns.index(design["bill_column"])
    months, market, bills = [], [], []
    for month, row in zip(table.months, table.values, strict=True):
        if not design["first_month"] <= month <= design["last_month"]:
            continue
        cells = [row[index] for index in (*parts, bill)]
        values = [value for value in cells if value is not None]
        if len(values) != len(cells):
            raise ValueError(f"the market has no value for {month:%Y-%m}")
        months.append(month)
        market.append(sum(values[:-1]))
        bills.append(values[-1])
    first, last = design["first_month"], design["last_month"]
    expected = (last.year - first.year) * 12 + last.month - first.month + 1
    if len(months) != expected or months != sorted(set(months)):
        raise ValueError(f"the file holds {len(months)} months of the window, not {expected}")
    return months, market, bills


def long_report(
    series: tuple[list[date], list[float], list[float]], study: Mapping[str, Any]
) -> dict[str, Any]:
    """Hold every share of bills beside the market, whole, by regime and by rolling window."""
    months, market, bills = series
    design, band = study["long"], study["mix"]["rebalance_band"]
    periods, shares = design["periods_per_year"], study["mix"]["shares"]
    rate = study["costs"]["long_rate"]
    rates = {"declared": rate, "stressed": rate * study["costs"]["stress_multiplier"]}
    books = {
        cost: {share: run_mix(market, bills, share, band, rates[cost]) for share in shares}
        for cost in COSTS
    }

    def table(cost: str, part: slice, whole: bool) -> Table:
        rows: Table = {}
        money = monthly_curve(months[part], bills[part])
        for share, book in books[cost].items():
            curve = monthly_curve(months[part], book.net[part])
            years = len(months[part]) / periods
            row: Row = dict(curve_measures(curve, money, periods, years))
            gross = monthly_curve(months[part], book.gross[part])
            row["cagr_gross"] = float(gross.iloc[-1]) ** (1.0 / years) - 1.0
            if whole:
                row["trading_days"] = float(book.trades)
            rows[share] = row
        return with_gaps(rows)

    rolling = {}
    for share in shares[1:]:
        costs = rolling_costs(
            books["declared"][0.0].net,
            books["declared"][share].net,
            design["rolling_months"],
            periods,
        )
        rolling[share] = {
            "windows": len(costs),
            "median": median(costs),
            "lowest": min(costs),
            "highest": max(costs),
            "share_ahead": sum(1 for cost in costs if cost < 0.0) / len(costs),
        }
    return {
        "months": len(months),
        "tables": {cost: table(cost, slice(0, len(months)), True) for cost in COSTS},
        "regimes": {
            regime["name"]: table(
                "declared",
                slice(months.index(regime["first"]), months.index(regime["last"]) + 1),
                False,
            )
            for regime in study["regimes"]
        },
        "rolling": rolling,
    }


def study_report(
    runs: Mapping[str, Mapping[float | str, FundRun]],
    series: tuple[list[date], list[float], list[float]],
    study: Mapping[str, Any],
) -> dict[str, Any]:
    """Measure both series and apply the frozen reading."""
    long = long_report(series, study)
    money = runs["declared"]["money"].net
    years = elapsed_years(money.index)
    funds = {
        "sessions": len(money),
        "money_cagr": (float(money.iloc[-1]) / float(money.iloc[0])) ** (1.0 / years) - 1.0,
        "tables": {cost: fund_table(runs[cost], study) for cost in COSTS},
        "starts": {
            start.isoformat(): fund_table(runs["declared"], study, start)
            for start in study["starts"]["sessions"]
        },
    }
    limits = study["reading"]["drawdown_tolerance"], study["reading"]["sharpe_tolerance"]
    readings = {}
    for name, part in (("funds", funds), ("long", long)):
        at = {cost: holds(part["tables"][cost], *limits) for cost in COSTS}
        readings[name] = {
            "holds_declared": at["declared"],
            "holds_stressed": at["stressed"],
            "reading": cash_share_reading(at["declared"], at["stressed"]).value,
        }
    worst = min((Reading(values["reading"]) for values in readings.values()), key=SEVERITY.index)
    return {
        "hypothesis_id": study["hypothesis_id"],
        "configurations": len(study["mix"]["shares"]),
        "reading": worst.value,
        "readings": readings,
        "funds": funds,
        "long": long,
    }


def number(row: Mapping[str, float | str | None], key: str) -> float:
    """Return a measure that has to be a number."""
    value = row[key]
    if not isinstance(value, float):
        raise ValueError(f"{key} is not a number")
    return value


def pct(value: float | str | None, digits: int = 1) -> str:
    """Return a fraction as a percentage, a missing one as a dash."""
    return f"{value * 100:.{digits}f} %" if isinstance(value, float) else "—"


def main_table(tables: Mapping[str, Table], stake: float) -> list[str]:
    """Return the table of one series, a row per share."""
    lines = [
        "| Money market | Net CAGR | Given up | Gross CAGR | Net CAGR, costs x2 | Volatility "
        "| Sharpe | Max drawdown | Formula | Worst 12 months | Worst calendar year "
        f"| EUR {stake:,.0f} becomes |",
        "| ---: |" + " ---: |" * 11,
    ]
    for share, row in tables["declared"].items():
        cells = [
            pct(share, 0),
            pct(row["cagr"], 2),
            pct(row["cagr_given_up"], 2),
            pct(row["cagr_gross"], 2),
            pct(tables["stressed"][share]["cagr"], 2),
            pct(row["volatility"]),
            f"{number(row, 'sharpe'):.2f}",
            pct(row["max_drawdown"]),
            pct(row["formula_drawdown"]),
            pct(row["worst_year"]),
            pct(row["worst_calendar_year"]),
            f"{stake * number(row, 'growth'):,.0f}",
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def fall_table(table: Table, unit: str) -> list[str]:
    """Return the dates of each book's worst fall, and how often it traded."""
    lines = [
        f"| Money market | Peak | Trough | Back at the peak | {unit} |",
        "| ---: | --- | --- | --- | ---: |",
    ]
    for share, row in table.items():
        lines.append(
            f"| {pct(share, 0)} | {row['peak']} | {row['trough']} | "
            f"{row['recovery'] or 'not yet'} | {number(row, 'trading_days'):.0f} |"
        )
    return lines


def compact(tables: Mapping[str, Table], label: str) -> list[str]:
    """Return CAGR and maximum drawdown per share for each sub-period."""
    shares = list(next(iter(tables.values())))
    lines = [
        f"| {label} | " + " | ".join(f"{pct(share, 0)}: CAGR, drawdown" for share in shares) + " |",
        "| --- |" + " ---: |" * len(shares),
    ]
    for name, table in tables.items():
        cells = [f"{pct(row['cagr'])}, {pct(row['max_drawdown'])}" for row in table.values()]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return lines


def markdown(report: Mapping[str, Any], study: Mapping[str, Any], commit: str, digest: str) -> str:
    """Return the study's report."""
    funds, long, readings = report["funds"], report["long"], report["readings"]
    costs = ", ".join(
        f"{pct(share, 0)}: EUR {number(row, 'costs_eur'):,.0f} "
        f"({number(row, 'rejects'):.0f} rejects)"
        for share, row in funds["tables"]["declared"].items()
    )
    lines = [
        "# What a fixed money-market share costs, and what it spares (retrospective)",
        "",
        f"Hypothesis `{report['hypothesis_id']}`: **{report['reading']}**, the worse of its two "
        f"readings (funds: {readings['funds']['reading']}, long series: "
        f"{readings['long']['reading']}). Frozen in "
        "[research/cash_share/cash_share.md](../../research/cash_share/cash_share.md) and "
        "[cash_share.toml](../../research/cash_share/cash_share.toml) before any book was run. "
        f"Generated by `scripts/run_cash_share.py` at `{commit[:7]}`, store `{digest[:16]}`.",
        "",
        f"**A choice of risk, not a strategy.** {report['configurations']} configurations were "
        "run, all are below, none is selected. The money-market history is a fund a PEA cannot "
        "hold (XEON).",
        "",
        f"## The funds, {study['funds']['first_session']} to {study['funds']['last_session']}, "
        "in euros",
        "",
        f"{funds['sessions']} sessions, all already examined: not out of sample. The money market "
        f"held alone: {pct(funds['money_cagr'], 2)} a year.",
        "",
        *main_table(funds["tables"], 10_000.0),
        "",
        "Sharpe ratios are in excess of the money market. Formula: `1 - (1 - D)^(1 - c)`, *D* "
        "being the drawdown without money market.",
        "",
        *fall_table(funds["tables"]["declared"], "Trading days"),
        "",
        f"Costs over the window, for EUR {INITIAL_CASH:,.0f}: {costs}.",
        "",
        "Read again from later sessions, a slice of the same run:",
        "",
        *compact(funds["starts"], "From"),
        "",
        f"## The US market and Treasury bills, {study['long']['first_month']:%Y-%m} to "
        f"{study['long']['last_month']:%Y-%m}, in dollars",
        "",
        f"{long['months']} months of a research series: one country, no fund fee, no tax.",
        "",
        *main_table(long["tables"], 10_000.0),
        "",
        *fall_table(long["tables"]["declared"], "Trades"),
        "",
        *compact(long["regimes"], "Period"),
        "",
        f"Return given up per year over every window of {study['long']['rolling_months']} months:",
        "",
        "| Money market | Windows | Lowest | Median | Highest | Windows where the share paid |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
        *(
            f"| {pct(share, 0)} | {row['windows']} | {pct(row['lowest'], 2)} | "
            f"{pct(row['median'], 2)} | {pct(row['highest'], 2)} | {pct(row['share_ahead'])} |"
            for share, row in long["rolling"].items()
        ),
        "",
    ]
    return "\n".join(lines)


def write_outputs(
    output: Path,
    report: Mapping[str, Any],
    runs: Mapping[str, Mapping[float | str, FundRun]],
    study: Mapping[str, Any],
    commit: str,
    digest: str,
) -> None:
    """Write the report, the verdict, every measure and the funds' net values."""
    output.mkdir(parents=True, exist_ok=True)
    text = markdown(report, study, commit, digest)
    (output / "study.md").write_text(text, encoding="utf-8")
    verdict = {
        key: report[key] for key in ("hypothesis_id", "reading", "configurations", "readings")
    } | {"commit": commit, "store_digest": digest}
    (output / "verdict.json").write_text(
        json.dumps(verdict, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    scopes: list[tuple[str, Table]] = []
    for name in ("funds", "long"):
        scopes += [(f"{name}_{cost}", report[name]["tables"][cost]) for cost in COSTS]
    scopes += [(f"funds_from_{start}", table) for start, table in report["funds"]["starts"].items()]
    scopes += [(f"long_{name}", table) for name, table in report["long"]["regimes"].items()]
    scopes.append(("long_rolling", report["long"]["rolling"]))
    with (output / "metrics.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["scope", "money_share", "measure", "value"])
        for scope, table in scopes:
            for share, row in table.items():
                writer.writerows(
                    [scope, share, measure, "" if value is None else value]
                    for measure, value in row.items()
                )
    pd.DataFrame(
        {
            "money" if name == "money" else f"share_{name:.2f}": run.net
            for name, run in runs["declared"].items()
        }
    ).to_csv(output / "equity.csv", index_label="session_date")


def main(arguments: list[str] | None = None) -> int:
    """Check the frozen inputs, run the study once, then report."""
    study = load_study()
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--store", type=Path, default=ROOT / study["funds"]["store"])
    parser.add_argument("--archive", type=Path, default=ROOT / study["long"]["archive"])
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parsed = parser.parse_args(arguments)
    output = parsed.output if parsed.output.is_absolute() else ROOT / parsed.output
    commit = checked_source(output)
    digest = checked_store(parsed.store, study["funds"]["store_digest_prefix"])
    coverage = json.loads((ROOT / study["long"]["inputs"]).read_text(encoding="utf-8"))
    series = load_long(parsed.archive, coverage, study)
    declared = build_runner(parsed.store)
    stressed = at_cost(declared, study["costs"]["stress_multiplier"])
    runners = {"declared": declared, "stressed": stressed}
    runs = run_funds(runners, study)
    report = study_report(runs, series, study)
    write_outputs(output, report, runs, study, commit, digest)
    print((output / "study.md").read_text(encoding="utf-8"), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
