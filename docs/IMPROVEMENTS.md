# Improvements still needed

Written on 2026-09-26, after the answer to the archive audit (9), and checked
against the code on 2026-12-31 (`05e36af`). This list records what still limits
what a result can claim, by priority. The first version of this note
(`35cb750`) contained errors that the audit pointed out; they are corrected
below, and each item says what is done, what remains to be done, and why.

Key: **P1** limits the validity of a result, **P2** limits its scope or its
reproducibility, **P3** is a matter of comfort or tooling.

## Done since the first version

| Item | What was done |
|---|---|
| 1.3 Execution model | `Sizing.AT_DECISION`: quantities set at the decision close, executed at the open, cut down to the cash available. `scripts/sensitivity.py`: the rotation loses 0.01 point with orders set the day before, nearly 4 points at doubled costs. That script and the rotation were removed from the code on 2026-10-11. |
| 2.1 Contested sessions | `metadata/conflict_reviews.toml`: the 13 conflicts are reviewed and settled in favour of Euronext, the listing venue, for the exact values reviewed. **The bar of 24 October 2025 cost 0.47 point, not the "about 4 points" I had written without measuring them.** |
| 2.3 Yahoo revisions | `scripts/report_yahoo_revisions.py`, run on 2026-12-30 on 19 series: no published close changed value, 99.4% of the sessions read twice at least 30 days apart ([DATA.md](DATA.md) §7). It proves nothing about the period before the first archive, September to October 2026. |
| 3.1 Run folder | `research.archive`: a run reread offline without recomputation, and recomputable from a verified copy of the store it read. Removed from the code on 2026-10-11. |
| 3.2 Environment | The Python version, the hash of `uv.lock` and the versions of numpy, pandas, pyarrow and scipy go into the `run_id`. |
| 4.1 Uncertainty | `analytics.uncertainty`: a paired block bootstrap between the strategy and its executable control. Over the README's period, the interval of the Sharpe ratios excludes zero: the rotation's Sharpe is the lowest. |
| 4.2 Hypotheses and verdicts | `research/hypotheses.toml`: the 19 existing runs are declared `EXPLORATORY`. Verdicts are events, with no rewriting of a run and no extra variant. The register of runs and its loader were removed from the code on 2026-10-11: since then each study writes its hypothesis in that file before its first run and counts its own trials. |
| 4.4 Executable comparator | The README suite compares the rotation with a buy & hold of the world fund subject to the same costs, lots and cash. The rotation was removed from the code on 2026-10-11; `research.references` holds the reference books a study measures a strategy against. |
| 5.1 Continuous integration | GitHub Actions: ruff, format, pyright and offline tests on every push, network tests every night. |
| Paper trading | `contract_id`, a journal of the complete economic state, committed code required, a session taken into account only once it is ready (23:00 Paris), journals under a lock. Removed from the code on 2026-10-11, restored on 2026-11-15 for SA16_it2 and its two references (`research/paper/`). |

## Corrections to the first version (archive audit 9)

- **1.5**: cash was **not** "penalised twice". The Sharpe ratio subtracts the risk-free rate once only. Unremunerated cash costs `(1 − w) × r_ref` as an opportunity cost; it is not a second deduction.
- **2.2**: US10Y is read by **no** current baseline (the gauge of `MomentumVix`, since removed from the code, was the VIX). Moving it to vintages moves no published figure.
- **2.5 and 4.5**: dated universes already exist, and the annual turnover and the average cash are already computed and shown in the report.
- **5.2**: paper trading must run after 23:00 Paris, the decision time, not "after the European close".
- **1.1**: a dividend on a held position is booked as a receivable on the ex-date, settled on payment. Cash on payment alone would create a false loss and then a false recovery.

## What remains

| # | Priority | Problem | What it would take |
|---|---|---|---|
| 1.1 | P1, before widening the universe | A dividend on a held line stops the run. A split is booked, Yahoo's raw prices are rebuilt across it, and a split-sized move that no action explains is refused, since 2026-12-30; a split Yahoo never reports then blocks its fund. | Entitlement accounting: a receivable on the ex-date, settlement on payment, declared withholding tax. For splits: a reviewed way to declare one the provider does not report. |
| 1.2 | P1, before widening the universe | A delisting of a held line stops the run. | A policy declared case by case: buyout, last tradable price, recovery value. |
| 1.4 | P2 | No cap on participation in volume. Costs per instrument exist since 2026-11-07 (`ExecutionModel.costs_by_instrument`), and only SA17 declares any. | A cap computed on a **past** volume (the day's volume is not known at the open), and a spread measured for each fund a study trades. |
| 1.5 | P3 | Cash earns nothing. | A declared deposit convention if one is wanted: rate obtained, accrued days, availability. It stays distinct from the Sharpe's reference rate. |
| 1.6 | P3 | Gross is an attribution at constant fills. | A run without fees as a counterfactual, under its own name. |
| 1.7 | P3 | A single account currency. | Cash accounts per currency and a valuation at the exchange rate available, before any non-euro asset. |
| 2.2 | P2, before any strategy that reads US10Y | US10Y is declared `RESTATED`. | ALFRED as `AS_OF_DECISION`. The adapter, the vintages table and the reader exist, and no instrument uses them. What is left is to declare US10Y that way and fetch one vintage per business day. No strategy and no paper plan reads it today. Since N08, every run that reads it says so in its report. |
| 2.4 | P2 | No second source covers ESE before 2024. | An independent historical source, for the periods actually to be used. |
| 2.5 | P2, before widening the universe | No dead security in the universes. | The data of the members that left: prices, events, dates. The dated-universe mechanism already exists. |
| 2.6 | P2 | A close Yahoo fills in late stays a hole. A bar served without its close is stored as it is, and the close that comes next is a revision, logged and ignored. Euronext covers CW8 and ESE; the Xetra and US series have no second source. Not seen on them so far. | A rule for a missing value the provider fills in, apart from a value that moves, or a review through `accepted_revisions.toml` each time. |
| 3.3 | P3 | No immutable generations of the store. | The run folders that kept a copy of the store were removed on 2026-10-11 (3.1). A study now has a store of its own under `runs/`, which is not committed. Generations would only be useful for a shared store. |
| 4.3 | P2 | No parameter sweep engine. | A declared grid, with rolling start dates and costs ×1 and ×2, each point counted as a trial of the study, and a budget of trials fixed in advance. 2018-2026 has already been examined: a sweep over it adds variants to deflate for, not evidence. |
| 4.6 | P3 | Signals S4/S5, `StrategyState`: neither is in the code. | Only after 4.3, otherwise variants multiply that cannot be judged. |
| 5.3 | P3 | 6 scripts of 51 have no test: `SA16_report`, `SA17_check_fund_calendar`, `SA17_screen_nav_jumps`, and three of SA15, a finished study left as it is (`SA15_download_data`, `SA15_download_gpt61_round4`, `SA15_report_gpt61`). The four that maintain the data are tested since 2026-12-31. No job runs `check_calendar_coverage.py`: the calendars end on 2027-12-31. | The same tests for the three of SA16 and SA17, if their study is taken up again: arguments, outputs, exit codes, double launch. A scheduled run of the calendar check. |
| 5.4 | P3 | French exercise notes remain in English docstrings, in 12 modules of `data/`. | Rewrite them when those files are taken up again. |
