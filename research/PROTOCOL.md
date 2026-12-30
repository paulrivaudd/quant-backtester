# Research protocol

Written on 2026-09-26, before any experiment it governs. Changing it is a
reviewed commit, and a change never applies to an experiment already run.

## 1. What is already spent

Every session of 2018-04-18 to 2026-09-17 on `ROTATION_2` has been looked
at: the baselines table and the reference rotation of the README cover all of
it, and those results shaped choices (the 60-session lookback, the VIX gate,
the monthly equal weight). **No stretch of that history is out of sample
any more.** A "holdout" carved from it now would be one in name only. The
figures of the README are development baselines, not evidence that a rule
works.

## 2. The one test left: the future

Two paper plans are committed before their start, `2026-10-01`, in
`research/paper/`:

| Plan | Strategy | Why |
|---|---|---|
| `ROTATION_2_MOMENTUM_60` | `MomentumRotation(lookback_sessions=60, top_n=1)`, every session | The README's reference rule |
| `ROTATION_2_BUY_AND_HOLD` | `BuyAndHold(ETF_WORLD)` | The control it has to beat after costs |

Each is fixed by a `contract_id`: the strategy's fingerprint and every
condition it is run under - costs, starting cash, schedule, timetable,
universe, limits, lot sizes, benchmark. `scripts/paper_trade.py` runs both
from their start to the last ready session - its 23:00 Paris decision instant
passed, and a close of that session for every instrument traded - and appends
every new session to the plan's log, with the commit that produced it. The log
holds what was done, not a summary: the decision, the orders, the fills with
their prices and costs, the rejects, the book and the cash. It refuses
uncommitted code and a run under another contract, and stops if a session
already logged comes out differently in any of those: a revised price the
plan already acted on is reviewed, never absorbed. Running it twice changes
nothing. A rule or a condition changed after the start is a new plan, with a
new start.

**Closed on 2026-10-11, then removed.** The two plans were closed before any
session was logged: the rules they name, and `scripts/paper_trade.py` with
them, were removed from the code that day, when only the catalogued strategies
and their reference books were kept; the last commit able to run them is
`cece9e3`. No result was read. The plan files and the code that ran a plan
(`quant_backtester.research.paper`) were then removed as well, by decision of
the owner: nothing was using them. They are in the history of the repository,
last at `a9e301f`. The rule stands without its tool: a strategy kept for
observation is run forward with its configuration frozen and is not read
before a year of sessions (section 6); how that is recorded has to be written
again before the first such run.

**Written again on 2026-11-15, for SA16_it2.** The recorder was restored from
`a9e301f` (`quant_backtester.research.paper`, `scripts/paper_trade.py`) and
three plans are committed before their start, `2026-11-17`, in
`research/paper/`: `SA16_IT2`, the configuration the SA16 study retained, and
its two references, `NASDAQ_BUY_HOLD` and `SA15_R4_TRIAL71`, under the
conventions of that study. What the second paragraph of this section says of
a plan, its contract and its log holds as written. Three things differ:

- a plan names the instruments it may hold, not a committed universe;
- the plans read a store of their own, `runs/paper_sa16_store`: the study's
  store, copied once and extended by `scripts/paper_update_store.py`. The
  study's store stays frozen at 2026-10-30;
- a session is logged only once the store holds every series up to what was
  published at its decision instant, so that a value arriving later cannot
  change a session already logged. The plans' own logs may be uncommitted
  when the script runs; nothing else may.

`research/paper/README.md` gives the commands and the reading: 252 sessions
(section 6), the 252nd being 2027-11-09.

**Reading the result.** No verdict before 12 months of sessions (about 255):
below that, the difference between two funds' returns is mostly one fund's
luck. At 12 months the comparison is net of costs, on the same sessions,
alongside exposure, turnover and drawdown, and it is reported whatever it
says.

## 3. Every experiment is registered

**Withdrawn on 2026-10-11.** `research/registry.jsonl` and the code that wrote
it (`quant_backtester.research.registry`, with the archive of a run and the
loader of the hypotheses) were removed by decision of the owner. Its nineteen
lines were all runs of the baselines removed the same day, and no script was
writing to it any more; they are in the history of the repository, last at
`a9e301f`. What follows in this section describes the register as it was.

What replaces it is narrower. A study counts the configurations it ran itself
and deflates its Sharpe ratios by that number, which it prints
(`results/<CODE>/study.md`); a variant tried outside a study is counted
nowhere. The second paragraph below still holds: a hypothesis is written in
`research/hypotheses.toml` before its first run.

Any backtest run to answer a research question is appended to
`research/registry.jsonl` (`quant_backtester.research.registry`): one line per
run, never edited, the rejected ones included, only from committed code. Each
line names its hypothesis, so a result can always be read with the number of
variants it took to find it. Running variants and showing the best without
that count is not allowed.

A hypothesis is written down before its first variant is run: what it
predicts, over which universe, and what result would refute it.

## 4. How a variant is judged

- **Neighbourhoods, not points.** A lookback of 60 means little unless 40 and
  80 say the same thing. A result that exists at one parameter value and not
  next to it is noise.
- **Start dates.** Every conclusion is checked on rolling start dates; a rule
  that only works from one start was timing, not a rule.
- **Costs.** Every variant is run at the declared cost model and at twice it.
  An edge that disappears at twice the costs is not one to trade.
- **Same yardstick.** Return, drawdown, exposure, average cash and turnover are
  compared with an executable baseline over the same sessions, not with an
  index. A lower drawdown bought with more cash is exposure, not skill.
- **No significance claim from two funds.** `ROTATION_2` is the thinnest
  cross-section a ranking can have; nothing on it generalises to momentum.

## 5. Before widening the universe

Adding distributing ETFs or equities needs, first, a model of corporate
actions on held positions (today a split or a dividend on a held line stops
the run), and a universe whose history is point-in-time, dead names included.
A larger universe does not compensate for events booked wrongly.

**Amended on 2026-12-30, for splits.** The paragraph above is the rule as it
was written, and is kept: until this date, a split on a held line stopped the
run. From this date:

- a split multiplies the quantity held by its ratio and divides the average
  cost by it, before the orders of the ex-date; the fraction of a share it
  leaves is paid in cash at the first opening price printed from the ex-date
  on, at no cost;
- a dividend or a spin-off on a held line still stops the run.

The rule is fixed while no fund held by a study or by a paper plan has split,
so it was not chosen on its effect on a result. It is not retroactive: the
studies finished before this date stay under the old rule, and are not run
again for it. The detail is in `docs/CORPORATE_ACTIONS.md`, section 3.

## 6. Models estimated inside a study (SA11, SA12, SA13)

Written on 2026-10-10, before the first run of SA12 and SA13.

A model re-estimated at every decision (the GARCH of `SA11`, the ARIMA and the
GARCH of `SA12`) or every month (the networks of `SA13`) gives forecasts that
are out of their estimation window. The *design* of the strategy on a history
already looked at is still retrospective: the last third of such a period is a
sub-period of robustness, never a validation sample.

- **The hypothesis, its parameters, its controls and its statuses are written
  in `research/hypotheses.toml` before the first fit on the store**, and the
  commit that holds them comes before the code that tests them.
- **A control is not a candidate.** `D0`, `D1`, `D2` of `SA12`, `C0` and the
  other variants of `SA13`, and the EWMA control of `SA11` carry research
  identifiers and no catalogue code. Each is a trial in the register that
  deflates a Sharpe ratio. None replaces the strategy after its test is read;
  adopting one is a new hypothesis.
- **Statuses.** An economic hypothesis ends as `INSUFFICIENT_EVIDENCE`,
  `NOT_SUPPORTED`, `UNCERTAIN` or `SUPPORTED_RETROSPECTIVE`, sufficiency of the
  sample and operational quality being judged first. They answer the question
  that was registered and nothing wider.
- **Doubled costs are a second real run**, with the policy and the models
  unchanged - thresholds included.
- **A fitted artifact is used only after its information cutoff and its
  availability.** A monthly schedule of models is built before the backtest;
  a decision never loads "the latest model in the folder".
- **Prospective observation.** After the implementation, its configuration
  and the store are frozen, a strategy kept for observation starts at the first
  XPAR session after its code is actually available, with no real money, and
  is not read before 252 sessions. That start is never antedated.
