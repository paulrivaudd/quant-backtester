# Changelog

## Unreleased

### A fixed money-market share beside CW8 and ESE, frozen and run once (2027-01-01)
- **Run once at `6105ef8`: `SUPPORTED_RETROSPECTIVE`** on both series, at
  declared and doubled costs: the share scales the risk down and brings no free
  gain. Retrospective: 2018-2026 was already examined.
  - Funds, 2018-08 to 2026-10: 13.75% a year net and -33.6% at worst without
    money market, 12.62% and -31.0% with 10%, 11.40% and -27.6% with 20%,
    10.19% and -24.8% with 30%. At doubled costs: 13.73%, 12.59%, 11.39% and
    10.15%. Sharpe ratio 0.80 to 0.81 in all four.
  - US market and bills, 1926-07 to 2018-07: 10.02%, 9.58%, 9.02% and 8.43%;
    -83.7%, -79.8%, -75.4% and -70.0%. Sharpe ratio 0.43 to 0.44.
  - The prediction was right on every figure it gave.
  - `results/cash_share/study.md`.
- **Hypothesis `cash_share_beside_world_sp500`**, its prediction and its
  refutation criterion, in `research/cash_share/`: 10, 20 or 30% of money
  market beside half World, half S&P 500 only scales the risk down. The funds
  over 2018-08 to 2026-10, and the US market with Treasury bills over 1926-07
  to 2018-07. No share is selected. Committed before any book was run.
- `research/cash_share.py` and `scripts/run_cash_share.py`.
- No stored series and no published result changes.

### SA19: a trend filter that waits for unemployment, frozen and run once (2026-12-31)
- **Run once at `1af0dc1`: `NOT_SUPPORTED`**, the worse of its two readings.
  Net CAGR 12.1%, Sharpe 0.60, maximum drawdown -29.9%.
  - `UNCERTAIN` against the market held (10.2%, 0.42, -50.3%): ahead at
    declared and doubled costs and with the best exit undone, but the Holm
    p-value is 0.054 for a threshold of 0.05.
  - `NOT_SUPPORTED` against the trend filter alone (10.1%, 0.51, -24.6%): the
    CAGR and the Sharpe are higher, the drawdown is 5.2 points deeper for 2
    allowed. The Sharpe difference is not significant (p 0.16).
  - At doubled costs: 12.0% and 0.59, against 10.2% and 0.42, and 9.8% and
    0.49. The readings do not change.
  - **Three exits out of sixteen, 1974, 2002 and 2008, carry nearly all of the
    lead over the market.** With 2008 alone undone the drawdown is the market's.
  - The prediction had the readings right. It was too cautious on the lead over
    the market: 1.9 points of CAGR and 0.18 of Sharpe, for ranges that stopped
    at 1.5 and 0.15.
  - `results/SA19/trend_unemployment/study.md`.
- **Hypothesis `sa19_trend_unemployment_long_history_usd`**, its prediction and
  its refutation criterion, in `research/SA19/trend_unemployment.md` and
  `.toml`: the US stock market is left for Treasury bills only when its
  ten-month trend is down and unemployment is above its twelve-month average.
  1961-04 to 2018-07, against the market held and the same filter without
  unemployment. Committed before any return was computed.
- **Unemployment is read as it was published**: 688 ALFRED vintages, one per
  month end, acquired by `scripts/SA19_acquire_unemployment.py` and recorded in
  `research/SA19/unemployment_inputs.json`. Seven vintages of 1961 to 1963
  already held the current month; the design was amended to leave it unread,
  before any signal was computed.
- `research/sa19_unemployment.py` and `scripts/SA19_run_trend_unemployment.py`.
- No stored series and no published result changes.

### A price Yahoo serves late fills the hole it left (2026-12-31)
- **`VALUE_COMPLETED` (`WARNING`)**: a bar stored without one of its prices
  takes it from the next fetch that has it. It used to be treated as a revision,
  logged and ignored, so the hole was permanent.
- **No stored price moves.** An instrument with a second source (CW8, ESE) is
  never completed: Euronext may already have supplied the bar. A volume, a price
  that would make the bar inconsistent, and a hole a review accepted are left
  alone too.
- **A rebuild applies the rule to the archived fetches**, so it can fill an old
  hole. The comparison of 2026-12-30 saw a missing close served later on CW8 and
  ESE only, which the rule does not touch.
- On the paper run, a price that arrives after its session was logged can stop
  the run for review, as a late bar already did.
- No stored series and no published result changes.

### An action Yahoo reports late is named instead of dropped in silence (2026-12-31)
- **`ACTION_NOT_STORED` (`WARNING`)**: an update stores only the actions of the
  days it asks for again, about the last five sessions. A dividend Yahoo adds
  later was ignored without a word, and the adjusted prices before its ex-date
  stayed wrong. Each fetch now names every action Yahoo reports inside the
  stored history that the store does not hold, until it is stored.
- **Nothing is added by the warning**, and it does not refuse the fetch.
  `scripts/update_market_data.py --archive --only ID` fetches the whole history
  and stores the action.
- `update_market_data.py` and `paper_update_store.py` print this warning in
  full. The others are still only counted.
- No stored series and no published result changes.

### A report of what Yahoo revised, and of how much was read again (2026-12-30)
- **`scripts/report_yahoo_revisions.py`** compares the archived Yahoo answers of
  one or more stores with each other and, with `--refetch`, with the whole
  history as served now. An update reads only the last five sessions again, so
  a revision of an older one used to go unseen.
- **It says what was read again before it says what changed**: sessions read at
  least twice, and at least 30 days apart. Then the revised prices and volumes,
  the sessions added late or withdrawn, the corporate actions that changed, and
  which of these an update could not have met. `--csv` lists every difference.
- **It writes in no store**: today's answers stay in memory, a store with an
  interrupted write is refused rather than settled, and the files are listed
  before and after.
- **Measured on 2026-12-30** on 19 series: no published close changed value; late
  bars, provisional volumes and two late dividends are in `docs/DATA.md` §7.
- `data/revision_history.py` holds the comparison. The five sessions an update
  reads again are now named, `OVERLAP_SESSIONS`; the value is the same.
- No stored series and no published result changes.

### A split-sized move that no corporate action explains is refused (2026-12-30)
- **`UNEXPLAINED_SPLIT_MOVE` (`ERROR`)**: on an ETF or a stock, a fall of 25% or
  more, or a rise of 33% or more, between two consecutive prices blocks the
  promotion when the stored actions do not account for it. It used to be an
  `EXTREME_MOVE` warning, and a split the provider did not report would have
  entered the paper book as a loss. A split the prices do not show is refused
  too.
- **The series is judged as it would be stored**, bars and actions together, on
  the sessions the fetch brings. `rebuild_clean` judges the whole series: a
  store that already holds such a move is not rebuilt until it is reviewed.
- **`[[market_move]]` in `metadata/corporate_actions.toml`** records that the
  market made the move, for the two exact prices reviewed. No committed file
  changes, and the file of an existing store stays valid.
- No stored series and no published result changes.

### Yahoo bars of a fund that split are rebuilt instead of refused (2026-12-30)
- **`YahooSource.download` no longer refuses** an ETF or a stock with a split.
  The frame is archived as served; `request["splits"]` keeps every split Yahoo
  reports and the closes it serves around each ex-date after the start of the
  range. `split_check` then reads `"splits reported"`.
- **`YahooNormalizer` gives back the traded prices**: a price is multiplied by
  the ratios of the splits after its session and rounded to float32, a volume
  divided by them and rounded to a share. `rebuild_clean` replays the same
  values, since the splits are in the archive.
- **It refuses the bars when nothing shows that Yahoo restated them**: a jump
  across the ex-date, an ex-date not traded yet, or a ratio too small to
  verify. An update then stores nothing and catches up later.
- `scripts/check_yahoo_splits.py` compares the rebuilt closes of a real fund
  with Euronext's. It writes nothing.
- **`EuronextSource` asks for raw prices** (`adjusted=N`). The parameter was
  sent empty, which returns prices divided for the splits; the module said it
  changed nothing, checked on a dividend only. A session of before
  a split, first fetched after it, would have been marked `CONFLICT` and served
  as a hole. A fund that never split gets the same prices.
- An archive made before this change holds no split and gives the same bars, bit
  for bit. No stored series and no published result changes.

### A split of a held position is booked instead of stopping the run (2026-12-30)
- **The quantity is multiplied by the ratio and the average cost divided by
  it**, before the orders of the ex-date. What is left below a whole lot is
  paid in cash at the first opening price printed from then on, at no cost.
  `BacktestRecord.splits` and `fractions_paid` keep both, and the contribution
  by instrument counts the cash.
- **Prices of before the split are restated** where the run still needs them:
  the last known price, a stale close at the valuation, and the decision closes
  of `Sizing.AT_DECISION`. A fund that split between the decision and its first
  purchase was bought for the wrong amount.
- **An action learnt after the session's orders now stops the run.** A dividend
  or a split of a venue opening later than the execution instant passed unseen.
  A dividend or a spin-off on a held position stops the run as before.
- **Paper logs**: a session with a split carries a `corporate_actions` key.
  Every other line keeps its exact form, and no contract id changes.
- No published run is concerned: none held a fund that split.

### The archive replay is a library module (2026-11-15)
- `research/archive_replay.py` holds `record_month`, `checked_bytes` and
  `replay_french`, which lived in `scripts/SA16_run_long_history.py` and
  were imported from there by SA18's script. They have their own tests
  (`tests/research/test_archive_replay.py`).
- A Ken French file is hashed once on replay instead of twice, by
  `checked_bytes`, with the message every other archived file gets, and
  before anything else of its record is read. The module depends on no
  study's code. A record month not written `YYYYMM`, or a retrieval instant
  without a timezone, is refused by name; the committed records have neither.
- The tests of `paper_update_store.py` no longer read this checkout through
  git: what git tracks is tested on a repository created for the test.
- The reports of SA18 and of the SA16 long-history study are identical before
  and after, compared whole on the archived inputs.

### Cleanup after the review of the paper run: no behaviour changes (2026-11-15)
- **One reading of what differs from the commit.** `provenance.changed_paths`
  replaces three copies of the same git calls, in `paper_trade.py`,
  `SA16_run_long_history.py` and `SA17_run_study.py`; each script keeps only
  its own rule on the paths.
- **One hash-checked replay of the archives.** `checked_bytes`,
  `replay_french` and `record_month` of `SA16_run_long_history.py` are used
  by SA18's script instead of a copy. The reports of SA18 and of the SA16
  long-history study are identical before and after, compared whole on the
  archived inputs.
- **Tests for what had none**: `tests/research/test_journal.py` (the lock),
  and `tests/scripts/test_paper_update_store.py` now holds the store script's
  tests, with its `main`: exit code, evidence file, the note on a repository
  that moved on, adoption from a clean checkout only.
- **Docstrings completed** on `contract_of`, `contract_id`, `entries_of` and
  the public functions of the two paper scripts.
- **After its review**: `changed_paths` reads the whole checkout from any
  folder of it and names a changed link itself, not its target; a checkout
  git calls dirty while no file differs from the commit (a change staged,
  then undone) is no longer let through by the three scripts, which read an
  empty set as "only allowed files changed"; the shared replay helpers have
  their own tests and refuse a file the coverage records do not name.

### Paper run: the store can take a reviewed decision, and a waiting session says why (2026-11-15)
- **The paper store keeps the metadata it was seeded with.**
  `paper_update_store.py` applied the study store's rule, which refuses any
  difference from the repository's registry: an instrument added for another
  study would have stopped the daily update, and a reviewed decision could
  not be recorded short of deleting the manifest by hand. A difference is now
  reported and does not reach the store. `--adopt-metadata REASON` replaces
  the store's metadata by the committed one, from a clean checkout, and
  appends what changed, why and the commit to the store's
  `metadata_changes.jsonl`. Metadata edited in place is still refused. Line
  endings are not a difference (the study's store was built under Windows).
- **A session held back names the series it waits for**
  (`paper.series_short_of`, `paper.session_held_back`, printed by
  `paper_trade.py`). The completeness check is unchanged, and is now
  described as what it is: a series is shown whole by an observation stored
  at or after its publication bound, and where that bound is a day without
  one (the Sunday, for a rate released the next session; a publisher's
  holiday) the session is logged with the next observation, a day or so
  late. The check was not loosened: a day without a value cannot be told
  from a value a provider serves late, and a session logged before a value
  its decision could read would break the plan.
- **After a second review**, before the merge: `paper_trade.py` refuses a
  store whose metadata is not the one it recorded, as the update does; an
  adoption sets the old folder aside and puts it back if it was interrupted,
  so its record never describes a change that was not made; only files git
  tracks are adopted; a log holding blank lines gets its header; a fragment
  committed with a log does not make its repair an edit; a log git cannot be
  asked about stops the run instead of passing for a new one; the log is read
  once per check, and bytes that are not text are reported as damage.
- No plan, contract or start date changes.

### Paper recorder: four guards tightened after review (2026-11-15)
- **A committed log may only grow.** `paper_trade.code_state` let any changed
  `research/paper/*.jsonl` through, so a log deleted or shortened would have
  been written again from today's store. Only a log not committed yet, or
  one whose committed bytes are still the beginning of the file, is let
  through now.
- **An interrupted append no longer blocks the run.** A run's lines are
  written in one call and synced to disk. What follows the last line break is
  ignored on reading and removed by the next append, which logs that session
  whole. A complete line that cannot be read stops the run with
  `PaperPlanBroken`.
- **An empty log file** is a log with no session, not an `IndexError`.
- **`advance` checks the contract on every call**, including a day when no
  session is ready, and no longer reports a started plan as "starts on" when
  it has no commit to log with (a state a clean checkout cannot be in).
- No plan, contract or start date changes.

### A second case study (2026-11-15)
- `docs/CASE_STUDY_NASDAQ.md`: the three frozen tests on 1975-01 to 2018-07
  (SA16's rule, its levered variant, SA18's trend filter), their written
  predictions against their outcomes, and the paper run that follows. Linked
  from the top of the README. No new result.

### README brought up to date (2026-11-15)
- "My contribution" is written: the data layer and SA1 to SA10, the later
  studies as experimental records, and what was done with AI tools.
- "Status" is a table of the layers with their tests. The research section
  gives SA17's two studies and their statuses, the two long-history tests of
  SA16, SA18, and the paper run. The case study is linked from the top.

### Paper run of SA16_it2: the recorder restored, three plans committed (2026-11-15)
- **Three plans start on 2026-11-17** (`research/paper/`): `SA16_IT2`, the
  configuration the SA16 study retained, and its two references,
  `NASDAQ_BUY_HOLD` and `SA15_R4_TRIAL71`, each under a `contract_id` and the
  conventions of the study. Nothing is read before 252 sessions (2027-11-09).
- **The recorder of 2026-10-11 is back** (`research/paper.py`,
  `research/journal.py`, from `a9e301f`), by decision of the owner. A plan
  now names its instruments instead of a committed universe.
- **New rule: a session is logged only when the store is complete for it.**
  `last_complete_session` compares what the store holds of every series with
  what was published at the session's decision instant
  (`MarketDataUpdater.published_until`, new), so a US close or a rate that
  arrives later cannot change a session already logged.
- `scripts/paper_update_store.py` copies the study's store once to
  `runs/paper_sa16_store` and extends it at the wall clock;
  `scripts/paper_trade.py` runs the plans and appends to their logs, the logs
  themselves being the only files allowed to differ from the commit.
  `SA16_download_data.build_updater` takes an optional clock; the study's
  store and its frozen end are unchanged.
- `research/PROTOCOL.md`, section 2, says what was written again.
### SA18: a trend filter on the long history, frozen (2026-11-15)
- **Run once at `5fef32d`: `NOT_SUPPORTED` against both references.** Net
  CAGR 9.4% against 12.0% and 11.8%; Sharpe 0.35 against 0.42 and 0.43;
  volatility 16.9%; maximum drawdown -46.1% against -79.6% and -75.0%. The
  book held the growth portfolio in 70% of months and switched 85 times.
  **The prediction was too favourable**: it gave a CAGR of 11 to 13.5%, a
  Sharpe of 0.50 to 0.60 and 40 to 70 switches; only the volatility, the
  drawdown and the share of months invested fell in their ranges. The filter
  earned its keep in 2000-2009 alone (4.9% a year against -6.2%) and lagged
  the growth portfolio in the four other regimes. On the earlier months
  (1927-07 to 1974-12, deciding nothing) it is ahead, 9.9% against 9.2% with
  a Sharpe of 0.50 against 0.37, the difference not significant (p 0.38).
  `results/SA18/trend_long_history/study.md`.
- **Frozen before any level, average or return of the rule was computed.**
  `research/SA18/trend_long_history.md` and `.toml`: the growth portfolio of
  SA16's long-history tests held over a month when its total-return level
  ended the month before above its ten-month average (Faber 2007), the
  Treasury bill otherwise; 1975-01 to 2018-07 against the same two
  references, 10 basis points a switch. Hypothesis
  `sa18_trend_filter_long_history_usd`, with its prediction. **Not blind**:
  the third hypothesis read on these months, and a published rule. The
  growth portfolio's 1927-07 to 1974-12 months are reported beside it.
- `research/sa18_trend.py` and `scripts/SA18_run_trend_long_history.py`. The
  archive and coverage record are SA16's; nothing is downloaded.

### History rewritten without the Claude co-author line (2026-11-14)
- 32 commits of 2026-11-07 to 2026-11-14 carried a `Co-Authored-By: Claude`
  line: the WSL clone had not enabled `.githooks/commit-msg`. They were
  rewritten without it, which changed the hash of 43 commits from `b0951d5`
  onwards. Trees, authors and dates are unchanged.
  `docs/HISTORY_REWRITE_2026-11-14.md` maps every old hash to its new one;
  the entries below and the study reports still cite the old ones.

### SA16: it2's rule with leverage on the long history, frozen (2026-11-14)
- **Run once at `c372612`: `NOT_SUPPORTED` against both references.** Net
  CAGR 11.6% against 12.0% and 11.8%, at a volatility of 21.9%; Sharpe 0.41
  against 0.42 and 0.43; maximum drawdown -69.8% against -79.6% and -75.0%.
  The prediction was too favourable on two counts: it gave a CAGR of 12 to
  12.5% and a drawdown of -55% to -65%. Leverage gives back most of the
  drawdown the unlevered rule saved, and the loan costs about half a point a
  year. `results/SA16/levered_long_history/study.md`.
- `research/SA16/levered_long_history.md` and `.toml`: the same weights held
  at a leverage matching the book's volatility to its growth asset's, at most
  twice the equity, the loan paying the bill plus 1% a year. Hypothesis
  `sa16_it2_levered_long_history_usd`. **Not blind**: the same 523 months
  were read once; the design says what that leaves the test able to show.
- `run_levered_book` and `matched_leverage` in `research/sa16_long_history.py`;
  `scripts/SA16_run_levered_long_history.py`.

### SA16: the long-history test of it2, frozen (2026-11-14)
- **Run once at `3556e4d`: `NOT_SUPPORTED` against both references**, as
  predicted. Over 523 months net of costs the rule returned 10.8% a year
  against 12.0% for the growth portfolio and 11.8% for the Nasdaq Composite
  without dividends; its Sharpe ratio is 0.45 against 0.42 and 0.43 (not
  distinguishable), its maximum drawdown -44.5% against -79.6% and -75.0%.
  `results/SA16/long_history/study.md`.
- **Frozen before any return was computed.** `research/SA16/long_history.md`
  and `long_history.toml`: SA16_it2's rule on monthly research series in US
  dollars over 1975-01 to 2018-07, months SA16 never saw. Hypothesis
  `sa16_it2_long_history_usd`, with its prediction, in
  `research/hypotheses.toml`.
- **New World Bank Pink Sheet adapter** (`data/sources/world_bank.py`) for
  gold's monthly average price, and the 12-industry table in the Ken French
  adapter. `scripts/SA16_acquire_long_history.py` archives the inputs;
  `research/SA16/long_history_inputs.json` records their hashes.
- `research/sa16_long_history.py` and `scripts/SA16_run_long_history.py`
  hold the study. SA17's acquisition script names its three French tables
  instead of taking every table the adapter knows.

### SA17: the executable study, run and reviewed (2026-11-14)
- **Gate 2d passed.** The Dukascopy archive is complete (272 hourly and 48
  minute files); the hourly and minute rates agree on the 24 seeded sessions.
  `research/SA17/admission.md` records it, with the owner's decision to resume
  the acquisition after the host's outage.
- **The study ran**: 16 runs on `runs/sa17_study_20261108`, reported in
  `results/SA17/study.md`. `PROVISIONAL_NOT_ADMITTED`; formal verdict
  `INSUFFICIENT_EVIDENCE`. Provisional readings: `NOT_SUPPORTED` against the
  references and against `no_volatility_target`, `UNCERTAIN` against the other
  three controls.
- **The report changed after its review; no result did.** The runs were done
  again with the corrected runner. Every curve, fill, order, reject, weight
  and decision file is byte-identical to the first run, and so is every test,
  Holm p-value, reading and regime figure. Three things differ in the report:
  - "Decisions kept, input unreadable" read 409, 2112 and 422 for `SA16_it2`,
    `Nasdaq_buy_hold` and it2's C1. It counted every decision that held its
    positions; it now counts those that name an unreadable input: 0 for each.
  - Gate 2d read `MUST_PASS_BEFORE_RUN`, the text `study.toml` froze. It is
    now read from the store's record of the verification. `study.toml` is
    unchanged.
  - `summary.json` no longer has `candidate_drawdown_x2_check`, which held the
    last session's date.
- **Registry and typing.** `research/hypotheses.toml` records the formal
  verdict, `INSUFFICIENT_EVIDENCE`. Twelve pyright diagnostics are fixed
  without a change of behaviour; the runs were done a third time on the
  changed files and are again identical.
- **Runner and store builder.**
  - The environment and the producing files are sampled again after each run;
    the earlier check compared the batch's snapshot with itself.
  - A failed run gives back its empty reservation, and an interrupted one is
    reported as incomplete. A failed store build leaves no folder behind.
  - A study window the frozen decisions do not cover is refused, as is a
    `ListedSessions` run no listed date falls in.
  - A trial with a zero per-session Sharpe stays in the deflated Sharpe's
    dispersion. The report's block columns follow `[inference]`; cost levels
    other than x1 and x2 are refused before any run.
  - The NAV ingestion ends at `[window].end` instead of a constant of its
    own. The rebuilt store has the digest of the one the study used.

### SA17: review follow-up before the executable run (2026-11-08)
- Cache identity hashes producing source and configuration contents, independently
  of HEAD; generated output may dirty the checkout during read-back. Other
  uncommitted changes remain refused. The batch captures one environment snapshot
  for cache keys and recorded configurations.
- Gate 2d reads the committed 24-date design, enforces the frozen tolerance and
  staleness limits, and checks finite recorded quotes and their difference.
  Design mismatches and failed quote comparisons have distinct diagnostics.
- The repository watchdog counts only expected complete files and does not need
  a manifest to detect progress. The existing running watchdog is unchanged.
- Output directories are reserved before computation; completion markers and
  artifact hashes protect read-back. Existing directories are never replaced.
  External report paths work, and file I/O errors retain their own diagnostics.

### SA17: pre-run review corrections (2026-11-08)
- Saved-run identity now includes the code revision and dependency environment,
  so a code correction cannot silently reuse an earlier result.
- Runs are staged and published only after all artifacts and their completion
  manifest are written. Reuse verifies every artifact hash; incomplete or
  mismatched output is preserved and requires a new output folder.
- The store builder requires gate 2d's exact 24 seeded verification dates,
  seed and successful comparisons, rather than trusting a self-reported count.
- These are implementation corrections; frozen study parameters are unchanged.

### SA17: the executable run, frozen and tooled (2026-11-08)
- **Frozen before any code or run.** The amendment "Executable run: frozen
  schedule and assumptions" (`research/SA17/protocol.md`) and
  `research/SA17/study.toml` were approved by the owner, then committed and
  pushed as `15e67dc` before the study code.
  - The run is `PROVISIONAL_NOT_ADMITTED`: gates 2c and 2e stay partial, so
    the formal verdict is `INSUFFICIENT_EVIDENCE`.
  - The amendment fixes the 99 decision dates, the window (2018-08-01 to
    2026-10-30), the 8 books at ×1 and ×2, every fund's costs, the inference
    and the provisional reading.
- **New `XLON` calendar**, generated in `research/SA17/calendars/` beside the
  grid. The declared NAV release counts its one-business-day lag on it.
- **`SsgaNavNormalizer(declared_release=True)`.** It accepts a release rule a
  study declares (a lag of at least one session, no retrieval floor). The
  registered instance still requires the retrieval floor.
- **New `DukascopyUsCloseNormalizer`.** It turns the verified US-close
  EUR/USD table into levels. It checks mid, bid ≤ ask, a bar ending no later
  than the instant read, the New York date, and that no release comes before
  the instant. It is not registered: no live adapter serves that table.
- **New `backtest.schedule.ListedSessions`.** It replays decision dates
  derived beforehand from published calendars. The dates and their rule are
  part of the run's identity, and a listed date that is not a session is
  refused.
- **New `research.sa17_contract.month_end_release_decisions`.** It derives
  SA17's decision dates from the grid, London and Paris calendars and the
  declared release. A test checks it against the 99 dates in `study.toml`.
- **New `scripts/SA17_build_study_store.py` and `scripts/SA17_run_study.py`.**
  - The store builder copies `runs/sa17_store`, replays the NAVs under the
    declared release and checks every value against the retrieval-floored
    store. It loads the FX only if 2d's verification passed.
  - The runner refuses a schedule, store digest or decision time that differ
    from the frozen ones. It reads back any run whose signature it already
    saved.

### SA17: the mechanism study on Ken French industries, run (2026-11-07)
- **Frozen before any score.** `research/SA17/protocol.md` ("Mechanism study:
  frozen design"), `research/SA17/mechanism.toml` and the hypothesis
  `sa17_mechanism_ken_french` were committed and pushed before the study code
  existed.
- **New `analytics.uncertainty.paired_stationary_bootstrap`.** It uses geometric
  blocks around a declared mean and circular wrap, and returns a p-value; the
  SA17 protocol asks for it. Also new: `holm_adjusted`.
  `paired_block_bootstrap` is unchanged.
- **New `research/sa17_mechanism.py`.** It forms the candidate (top industries
  by residual momentum, scored by the signal's `residual_fit`), plain 12-1
  momentum and equal weight every month, with drifted weights and
  proportional costs. It replays the archived ZIPs offline after checking
  their hashes.
- **New `scripts/SA17_run_mechanism_study.py`.** It writes `study.md`,
  `metrics.csv` and `verdict.json` into a new folder. It refuses a dirty
  checkout and writes no wall-clock time; a second run gave byte-identical
  files.
- **Result** (`results/SA17/mechanism/study.md`, 10 industries, 1929-07 to
  2026-09):
  - against plain 12-1 momentum `UNCERTAIN`: Sharpe difference +0.001
    [−0.060, +0.068];
  - against equal weight `SUPPORTED_RETROSPECTIVE`: +0.081 [+0.017, +0.147],
    Holm p 0.027, +0.050 at ×2 costs.
  - The 49-industry robustness check puts the residual ranking *below* plain
    momentum. The hypothesis is `UNCERTAIN`.
  - What it means is in `research/SA17/README.md`.
- **`runs/sa17_store` downloaded again** (2026-11-07 21:10 UTC). All 16 series
  validated, with the same coverage as before.

### SA17: admission gates of the executable study (2026-11-07)
- **`research/SA17/admission.md` tracks the five gates of the protocol.**
  - 2a, fund valuation calendar: passed. Every missing NAV date is a UK
    holiday, as the prospectus's Business Day definition says
    (`scripts/SA17_check_fund_calendar.py`).
  - 2b, fund actions: passed on the data (`scripts/SA17_screen_nav_jumps.py`).
  - 2c, historical publication: partial; the owner chose the prospectus rule
    as a declared assumption.
  - 2d, EUR/USD at the US close: in progress, from Dukascopy.
  - 2e, execution prices: partial; the engine's refusals stand.
- **New calendar `XNYS_XLON`.** It holds the NYSE sessions on which London is
  open too, in `research/SA17/calendars/`, generated by
  `scripts/generate_calendars.py` (which gains `--only`).
  - It is not in `market_data/metadata/calendars`: every run loading that
    folder hashes all of it, so the folder, and the identity of every run
    outside SA17, is unchanged.
  - `TradingCalendar` takes an optional `subset_of`, which the registry
    checks against the other calendar; `CalendarRegistry.observes` follows
    the chain.
  - A venue's own calendar records no such key in its definition.
- **Signals.** `load_month_end_window` and `NavRiskReturnsSignal` read a bars
  instrument on a declared subset of its venue.
  `SA17SectorResidualMomentum` takes `observation_calendar_id` (default
  `XNYS`), which changes its fingerprint; SA17 has never been run.
- **New `data/sources/dukascopy.py` and `scripts/SA17_acquire_fx.py`.**
  - They read EUR/USD at each XNYS session's close (13:00 on half days) from
    Dukascopy's hourly bars, skipping bars without a tick.
  - `build` fails unless a seeded sample agrees with the minute files.
  - Each file is recorded before it is moved into place, and a second refusal
    for too many requests stops the run.
  - `http_get_bytes` takes optional request headers.

### SA17: review fixes, before any run (2026-11-07)
- **Each decision reads its own previous completed month.**
  - `SA17SectorResidualMomentum` no longer takes `observation_cutoff`: a
    fixed date reused across a run would freeze every later window. The
    unused `max_age_sessions` goes too.
  - A completed-months signal given an explicit cutoff requires it to
    resolve to the last session of the month before the decision
    (`require_previous_month_cutoff` in `signals/windows.py`). A mid-month
    session of that month is refused: it would score a partial month as a
    completed one.
  - The protocol records the amendment, made before any run.
- **Month grid.** A cutoff falling before its month's first session no
  longer repeats the previous month end. A calendar with no session in a
  month of the window raises.
- **Configuration mistakes stop the run.** A currency, NAV, FX or calendar
  contradiction in the registry now raises. It used to return
  `INVALID_INPUT` at every decision and leave the book in cash. A fund
  delisted before the end of its window is `NOT_LISTED`.
- **History basis.** New `Signal.referenced_instruments()`: the market a
  fund is fitted on and the FX series its NAV is converted with enter the
  run's `history_basis` (audit N08, decision D23).
- **Costs.**
  - `CostModel.scaled` and `ExecutionModel.scaled` stress the
    per-instrument overrides as well as the default model;
    `replace(execution, costs=...)` left the overrides unstressed.
  - `load_sector_costs` requires exactly one override per traded sector,
    and accepts only `1.0` or the preregistered stress multiplier.
  - `ExecutionModel` with overrides hashes and pickles.
    `proportional_cost_rate` refuses per-instrument costs, which have no
    single rate.
- **No network I/O outside `data/`.** `SA17_acquire_research_inputs.py`
  fetches issuer pages and supplements through
  `SsgaNavSource.fetch_document`.
- **Docs.** `CLAUDE.md` describes the runtime and training halves of `ml/`.
  Numpy docstrings for the State Street, LSE and Ken French adapters and
  the power calculation.
- **No committed result changes.** Only the SA17 signals declare referenced
  instruments, and SA17 has not been run.

### SA17: market-adjusted sector momentum, implemented and not run (2026-11-07)
- **New signal `MonthlyMomentumSignal`**
  (`signals/cross_asset/residual_momentum.py`).
  - Reads month-end closes through the new `load_month_end_window` in
    `signals/windows.py`. Each month ends at the venue's last session on or
    before its last calendar day; a month end not served is `MISSING_INPUT`,
    never replaced. A fund whose history does not reach the window is
    `INSUFFICIENT_HISTORY` before its latest close is judged.
  - `RESIDUAL` scores the mean of a fund's recent OLS residuals against a
    market, over their sample standard deviation. `TOTAL` gives the
    compounded return of the same months, optionally gated on the same
    market.
- **New strategy `SA17SectorResidualMomentum`**, catalogued
  `SA17 - sector residual momentum`.
  - Holds the top three sectors in equal parts, scaled to a volatility
    target from the 63-session covariance; the rest goes to a monetary fund.
  - Keeps the book when an eligible sector or the covariance cannot be read.
  - `controls()` builds the four sector controls of the proposal.
- **Tests.** Offline signal and strategy tests: hand-computed values,
  comparisons with numpy, statuses, look-ahead guards and engine runs on a
  synthetic market.
- **SA17 research folder.** It now holds the acquisition registry, the
  sourcing note its header cited (written 2026-11-07, after the ten issuer
  listings were checked), the audit and acquisition scripts with their
  tests, and an updated README.
- **Data acquired, no strategy run.** `scripts/SA17_download_data.py` now
  builds `runs/sa17_store` from the project registry, the SA15 registries
  and the SA17 registry.
  - The SA17 registry gains the market factor `SP500TR` (`^SP500TR`, S&P 500
    total return in USD).
  - The store also holds XEON, the ECB EUR/USD rate and the funds of the
    external references, under their existing declarations.
  - The download of 2026-11-07 validated all 16 series with no error. The
    shared funds' bars are identical to SA16's.
  - Two coverage findings are recorded in `research/SA17/README.md`: sector
    funds with no trade on many sessions before 2021, and two missing Xetra
    sessions.
  - The currency of the regression, the start of the window and the
    treatment of no-trade bars remain open.

### The results in English (2026-10-31)
- **Reports regenerated in English.**
  - The scripts that write them are translated:
    `write_strategy_reports.py`, `run_review_diagnostics.py`, the SA16
    tables and figures, and the report sections of SA12 and SA13.
  - So is `research/commentary.toml`, the written analysis.
  - From the same exports, the French code first reproduced the committed
    files byte for byte. The 20 analyses, the diagnostics, the SA16 tables
    and the SA16 figures were then written again in English.
  - Every line keeps the same numbers. Tables, CSVs and figures other than
    SA16's are byte-identical. The diagnostics tables keep their values; only
    their row labels are translated.
  - The SA14 report and the diagnostics cite the commit their runs were made
    at.
  - The SA12 and SA13 sections were translated in the run exports they are
    written from; those studies were not run again.
- **Translated by hand, with every number checked:** `results/summary/README.md`
  and `results/SA16/study.md`.
- **SA16 robustness tables:** `SA16_run_study.py` now draws them with
  `robustness_markdown()`, a pure function of the saved `summary.json`.
- **Left in French, as written:** the preregistrations and iteration sheets
  (`research/hypotheses.toml`, `research/SA15_GPT-6.1/`, `research/SA16/`),
  and the SA15 reports with their frozen scripts. The README says so.

### The raw exports of results/ move to a Release (2026-10-31)
- **`results/` tracks 279 files, 28 MB, instead of 15,454 files, 330 MB.**
  - Kept: the reports, the summary tables, the figures, what each study froze
    (`selected.json`, `verdict.json`, the `*.sha256` files, the frozen drivers
    and inputs), and the history and fills of SA1 to SA14.
  - Moved: the other 15,175 files, all raw exports of SA15 and SA16. They are
    in `quant-backtester-results-7a2205d.tar.gz` (SHA-256 `475440c4…0583`),
    attached to the Release `results-archive-2026-10-31`. The archive holds
    `results/` at commit `7a2205d`, which also keeps them in the history.
- `results/ARCHIVE.md` says what is kept, how to restore the rest, and which
  scripts need it. The R4 report script, for one, computes its deflated Sharpe
  ratio on fewer curves when the earlier series are missing.
- The series 1, R4 and SA16 reports end with a pointer to the archive. The
  series 1 and R4 links to archived files now point to `7a2205d`.
- The R2 and R3 reports are left as they were, because their digest is
  recorded. No figure changes.

### Decision-time sizing values a line without a close at its last price (2026-10-31)
- **Fixed**: with `Sizing.AT_DECISION`, a line held at the decision whose close
  was MISSING (a session the provider did not serve) was valued at zero when
  the book was sized, so every other line was sized on an equity short of that
  line's weight: A and B held 50/50, asked to stay 50/50 with B's close
  missing, sold half of A. The line is now valued at its last known price, as
  the execution already valued a line without an open; its own order is still
  refused with `NO_DECISION_PRICE`, and a held line never priced raises
  `UnvaluablePosition`. Tests in `tests/execution/test_model.py`.
- `Sizing.AT_DECISION` is used by the common ETF study (SA1 to SA13), SA14,
  SA15 and SA16: the sessions exposed in their published results are counted
  in the pull request; no published result is rewritten by this change.
- **SA15 series 1**, the only study with a touched session (the execution of
  2025-10-27), carries an erratum at the top of
  `results/SA15_GPT-6.1/study.md`: a rerun with the fix moves the selection
  from 23.53% to 23.58% net on the control period and the `equal_weight`
  control from 32.90% to 33.30%; the selection, the verdict and the archived
  figures are unchanged.

### The documentation in English (2026-10-31)
- **Every file of `docs/` is in English**, with English names:
  `DONNEES.md` is `DATA.md`, `FORMULES.md` is `FORMULAS.md`, `GLOSSAIRE.md`
  is `GLOSSARY.md`, `AMELIORATIONS.md` is `IMPROVEMENTS.md`,
  `GUIDE_NOUVELLE_STRATEGIE.md` is `NEW_STRATEGY_GUIDE.md` and
  `OPERATIONS_SUR_TITRES.md` is `CORPORATE_ACTIONS.md`. The entries below keep
  the names the files had when they were written. No figure, formula or rule
  changes.

### SA16: technology and gold under a budget of risk (2026-10-31)
- **SA16 is catalogued** (`SA16 - growth gold budget`, `SA16RiskBudget`): US
  technology and gold held together at inverse-volatility weights scaled by a
  75/25 risk budget, rebalanced weekly through a 5-point band. On 2018-08-01
  to 2026-10-30 it beats Nasdaq held and SA15 R4 trial 71 net of costs (CAGR
  22.40%, Sharpe 1.321, drawdown -22.3%), at doubled costs, for 7/7
  neighbours and 7/7 restarts; its return edge is not significant and depends
  on the technology fund. Study: `results/SA16/study.md`.
- **New signal** `SpanScaledVolatilitySignal`: volatility over available
  closes, each return scaled by the sessions it spans, so a session the
  provider did not serve no longer blinds a 126-return window.
- **Two candidates not supported and kept**: a stepwise Nasdaq trend rule read
  at the New York close (it1) and a relative-momentum tilt of the budget (it3).
- **Isolated store** `runs/sa16_store` (`scripts/SA16_download_data.py`) with
  signal-only New York series (`^NDX`, GLD, HYG, IEF) and VIX3M; it
  reproduces SA15's archived runs to the cent.

### SA7 and SA8 run, on Xetra funds (2026-10-11)
- **SA7 and SA8 have results**, in the common study, on the funds registered
  for them: +60.2% net for SA7 (rank 5 of 11, score 49.8%), +10.5% for SA8.
  The other books' figures are those of the previous run to the cent; their
  scores move by less than a tenth of a point.
- **SA8 is reported outside the ranking**: its Sharpe ratio of 7.1, a
  money-market fund against a risk-free rate of zero, would have brought every
  other score down to about 1%.
- **Two reserves, measured in their analyses**: a Paris session Xetra does not
  hold leaves the funds without a close, and both rules then sell and buy back
  the next day (30 of SA7's 72 orders, 8 of SA8's 9); two sessions the provider
  does not serve keep SA7 in cash for 62 and 60 valuations.
- The diagnostics are regenerated on the new store: the same numbers, and two
  rows for SA7 and SA8 in the table of close-to-open gaps.

### The research package keeps what is used (2026-10-11)
- **Removed**: `research/registry.jsonl` (nineteen runs, all of baselines no
  longer in the code), the two paper plans of `research/paper/`, and the nine
  hypotheses of the baselines and of the exercises removed earlier that day.
- **Removed with them**, since no script used them any more:
  `quant_backtester.research.registry`, `.paper`, `.journal`, `.archive` and
  `.hypotheses`, with their tests.
- **Kept**: `research/hypotheses.toml` with the four hypotheses of the studied
  strategies (`SA11`, `SA12`, `SA13`, and `SA14` under the identifier it was
  written with), `research/PROTOCOL.md`, `research/commentary.toml`, and
  `quant_backtester.research.references`.
- **The protocol says what was withdrawn**: the common register of runs
  (section 3) and the tool of the paper plans (section 2). A study still counts
  its own trials and deflates by them; a variant tried outside a study is now
  counted nowhere.

### One folder of results per strategy, and one that compares them (2026-10-11)
- **`results/` is committed and has a shape**: `results/SA1` ... `results/SA14`
  each hold the strategy's `analysis.md`, its tables (`metrics.csv`,
  `yearly.csv`, `history.csv`, `fills.csv`) and its figures (`equity.png`,
  `drawdown.png`, `weights.png`, `orders.png`); `results/summary/` holds what
  compares the books (`ranking.csv`, `ranking_costs_x2.csv`, `yearly.csv`,
  `overview.png`, `equity_all.png`, `drawdowns_all.png`, `costs.png`), the
  diagnostics, the hand-written `README.md`, and the folders of the two
  references and of the control of `SA11`.
- **`research/reports/2026-10-10/` is emptied into it**: a report
  `strategy<CODE>_ResultsAndAnalysis_10102026.md` is now
  `results/<CODE>/analysis.md`, a study document `results/<CODE>/study.md`,
  the diagnostics `results/summary/diagnostics.md`. The written commentary is
  `research/commentary.toml`.
- **What a study script exports goes to `runs/`**, which is not committed:
  `runs/garch_study`, `runs/arima_garch_study`, `runs/signature_study`,
  `runs/sa14`, `runs/review_diagnostics`. These were the folders of `results/`.
- `write_strategy_reports.py` writes the folders (`--output results`,
  `--commentary research/commentary.toml`; `--stamp` is gone with the dates in
  the file names). Two figures are new, `weights_figure` and `costs_figure`;
  the others were already drawn by the comparison script and by `analytics`.
- No number changes: every table is read from the exports the reports were
  already written from.

### One flat folder of strategies, SA1 to SA14 (2026-10-11)
- **`ML1` is now `SA14`.** `strategies/SA14_neural_allocation.py`,
  `scripts/SA14_run_neural_strategy.py`, their tests, the `strategy_id`
  `SA14_neural_allocation` and the name `SA14 - neural allocation`. The code
  `ML1` is retired and not given again; the family `ML` has no member left and
  is removed. The registered hypothesis keeps its identifier,
  `ml1_neural_allocation`, and the frozen model (`d9bfd125bf69`) is the same
  file, loaded as before.
- **Every strategy module is at the root of `strategies/`**: `examples/` and
  `ml/` are gone, and `SA10_etf_ensemble.py` leaves `adaptive/`, which keeps the
  rules the strategies share. `from quant_backtester.strategies import ...`
  works as before for `SA1` to `SA12`.
- **`SA14` imports PyTorch when it is loaded**, and says so: its catalogue
  entry declares `extra="ml"`, the package does not import it, and the test
  that loads the catalogue without any extra leaves that one entry out.
- **The three reference books left `strategies/`**: `buy_and_hold.py`,
  `equal_weight.py` and `fixed_weights.py` are deleted, and `BuyAndHold`,
  `EqualWeightRebalance` and `FixedWeights` live in
  `quant_backtester.research.references`. They are what every study and a
  large part of the engine's tests are measured against, so the classes are
  kept; they are no longer exported by `quant_backtester.strategies`.
- The fingerprints of `SA1` to `SA14` and of the three books change once more
  with their module paths. No number of a result moves.
- Exports and options named after the old code follow: `sa14_inputs.csv`,
  `sa14_sensitivities.csv`, `--skip-sa14`, `results/sa14`.

### Only the catalogued strategies are kept (2026-10-11)
- **Removed**: every strategy without a catalogue code, except the three books
  the studies are measured against. Gone are `MomentumRotation`,
  `MomentumSingleAsset`, `MomentumVix`, `MovingAverageCross`, `GoldenCrossETF`,
  `MovingAverageBandETF`, `MovingAverageEntryExitETF` and `RateRegimeTrend`,
  with their tests.
- **Removed with them**, the scripts that ran nothing else:
  `run_baselines.py`, `sensitivity.py`, `paper_trade.py`,
  `run_golden_cross_exercise.py`, `run_moving_average_band_exercise.py`,
  `run_moving_average_entry_exit_exercise.py`, `run_rate_regime_study.py`,
  `run_session_segments_study.py`, and the figure of the golden cross.
- **Kept without a code**: `BuyAndHold` and `EqualWeightRebalance`, the
  references of every study, and `FixedWeights`, the constant-target control of
  the diagnostics. The signals, the analytics (`analytics/segments.py`
  included) and `quant_backtester.research` are untouched.
- **The two paper plans of 2026-10-01 are closed**, before any session was
  logged: `research/PROTOCOL.md` says so, and their files stay as records. The
  register and the hypotheses are not rewritten; the runs they name are
  reproduced from the commit each one records, the last being `cece9e3`.
- **The demo** (`scripts/demo.py`) runs `SA1` on the invented fund instead of
  the rotation. The tests of the runner that used a removed strategy as their
  example now use `SA1`, or a rule written in the test.
- **README**: the sections on the four baselines and on the golden cross are
  removed, and with them the figures of the reference rotation. The two reports
  it prints are the demo's, reproducible offline; the results of the catalogued
  strategies are in `research/reports/2026-10-10/`.

### Files of a catalogued strategy carry its code (2026-10-11)
- **Renamed**, so that a strategy's files are found by its code. Modules:
  `strategies/examples/SA1_world_ma20_benchmark.py`,
  `SA2_buffered_dual_momentum.py`, `SA3_smooth_moving_average.py`,
  `SA4_trend_filtered_pullback.py`, `SA5_relative_residual_tilt.py`,
  `SA6_realized_vol_control.py`, `SA7_factor_etf_blend.py`,
  `SA8_monetary_carry.py`, `SA9_vix_relief_entry.py`,
  `SA11_garch_vol_control.py`, `SA12_arima_garch.py`,
  `SA13_signatures_neurons.py`, `strategies/adaptive/SA10_etf_ensemble.py` and
  `strategies/ml/ML1_neural_allocation.py`. Study scripts:
  `scripts/SA11_run_garch_study.py`, `SA12_run_arima_garch_study.py`,
  `SA13_run_signature_study.py`, `ML1_run_neural_strategy.py`. Their test files
  follow (`test_SA11_garch_vol_control.py`, `test_SA11_run_garch_study.py` ...),
  and the five figures of the `SA11` study (`SA11_equity_common.png` ...).
- **Not renamed**: what several strategies share (`signals/`, `ml/`, the rules,
  `run_etf_strategies_comparison.py`, `run_review_diagnostics.py`,
  `write_strategy_reports.py`, `test_etf_strategies.py`) and the examples that
  have no catalogue code (the baselines and the exercises). The classes and the
  `strategy_id` of every strategy are unchanged, and
  `from quant_backtester.strategies import ...` works as before.
- **Fingerprints of `SA1` to `SA13` and `ML1` change**: the module path is part
  of a strategy's `definition()`. No number of a result moves. No committed
  record holds one of these fingerprints: the register and the two paper plans
  are about the baselines, whose modules keep their names, and the frozen model
  of `ML1` (`d9bfd125bf69`) loads as before. A run exported before this change
  carries the earlier fingerprint of its strategy.
- The entries below, the dated reports and the pre-registered hypotheses keep
  the names their files had when they were written.
- One test of the `SA13` study patched three scripts through `sys.modules`, and
  passed only while its file was collected after the others: it now reaches
  them through the functions the script holds.

### SA13 - Signatures Neurons (specification of 2026-10-10)
- **New strategy `SA13`** (`SignaturesNeurons`): `ETF_WORLD` is held while a
  neural additive model reading the 13 coefficients of the order-3
  log-signature of its last 60 sessions - cumulative log return, cumulative
  relative turnover, session time, the constant displacement of time removed -
  forecasts a positive simple return from the next open to the one after it.
  Entry above 20 bp, hold above zero, read on the position actually held; the
  weight is that of `SA6` (larger of the 20- and 60-return volatilities).
- **`signals/signatures/`**: the path (`path.py`) and the log-signature
  (`logsignature.py`, `esig` with the `roughpy` backend, Hall basis checked
  key by key), the nine classical indicators and the raw trajectory of the
  controls, several explanatory processes concatenated by blocks.
- **`ml/signatures/`**: configurations, models written in NumPy for inference
  (`models.py`), frozen artifacts identified by content and the monthly
  `SignatureModelSchedule` (`artifacts.py`), the monthly calibration with its
  purge at both boundaries (`training.py`, PyTorch).
- **New signal** `SignatureReturnSignal`: the forecast of the month's model,
  used only after its information cutoff and its availability; a month
  without a model is a status and a reason, a model of the future stops the
  run.
- **`scripts/run_signature_study.py`**: the calibrations, `SA13`, its eight
  controls (same risk without the filter, Ridge, order 2, no volume, classical
  indicators, raw trajectory, two context variants), every comparable book
  re-run on the same months, the forecasts, their composition and the status
  of the registered hypothesis.
- **New extra `signatures`**: `esig`, `roughpy`, `scikit-learn`. Every import
  is lazy: the catalogue and the other strategies need none of them.

### Reports of SA12 and SA13 (2026-10-10)
- **`scripts/write_strategy_reports.py --only <CODE>`** writes the report of a
  strategy from its own study: the ranking of every book of that study, the
  section the study wrote for it (`report_extra_<CODE>.md`), headings for the
  columns the study adds to a history, and the period and context its
  commentary states. A control of a later study has no report.
- **Results.** `SA12`: -1.72% net against +64.07% for the same sizing without
  the filter; hypothesis `INSUFFICIENT_EVIDENCE` (29 completed episodes for
  30). `SA13`, on its test period 2023-01-02 to 2026-10-09: -3.53% net against
  +62.09%; hypothesis `INSUFFICIENT_EVIDENCE` (8 completed episodes for 30).
  Reports and studies in `research/reports/2026-10-10/`.

### SA12 - ARIMA GARCH (specification of 2026-10-10)
- **New strategy `SA12`** (`ArimaGarch`): `ETF_WORLD` is held while an
  ARIMA(1,0,1) on adjusted open-to-open log returns forecasts a positive
  return two steps ahead - the first session an order filled at the next open
  can be held over - at a weight sized on the two-step variance
  `v2 = h2 + (phi + theta)^2 h1` of a GARCH(1,1) fitted on the ARIMA
  innovations. Entry above 20 bp, hold above zero, read on the position
  actually held. Its three controls (no filter, EWMA variance, constant mean)
  are the same class with one parameter changed and carry no catalogue code.
- **New signal** `ArimaGarchForecastSignal`: one joint fit per decision, the
  mean as its value and the variance and diagnostics as columns.
- **`load_adjusted_open_window`** in `signals/windows.py`: opens adjusted by
  the corporate actions known at the decision.
- **New module** `analytics/return_forecast.py`: a forecast paired with the
  return from the open after its origin to the next one; mean, sign and joint
  loss.
- **`scripts/run_arima_garch_study.py`**: the study, its exports and the
  status of the registered hypothesis. `statsmodels` is named in the `stats`
  extra.
- **`scripts/run_garch_study.py` keeps its participants**: a strategy
  catalogued after 2026-10-10 does not enter the SA11 study or its register of
  trials.

### SA11 - GARCH vol control (specification of 2026-10-10)
- **New strategy `SA11`** (`GarchVolControl`): the exposure to `ETF_WORLD` is
  `min(1, 12% / max(sigma, 5%))` with `sigma` the one-step forecast of a
  zero-mean GARCH(1,1) with Student innovations, estimated again at every
  decision on the 756 log returns known then. A fit refused on valid data
  falls back on an EWMA (0.94) of the same window, and says so. Its control,
  `EwmaVolControl`, applies the same rule to the EWMA alone and has no
  catalogue code.
- **New signals** `GarchVolatilitySignal` and `EwmaVolatilitySignal`
  (`signals/models/garch.py`), with `forecast_garch`, a pure function of its
  returns and configuration, in decimal units.
- **New optional dependency**: the `stats` extra (`arch`). Every other
  strategy, the catalogue and the class of `SA11` import without it; a run of
  `SA11` without it stops at `validate()` with `MissingDependency`.
- **New module** `analytics/volatility_forecast.py`: ex-post pairing of a
  forecast with the next session's return, QLIKE with a counted metric floor.
- **`scripts/run_garch_study.py`**: the common-period comparison
  (2021-04-01 to 2026-10-09), ranked by `QUALITY_V1` with an explicit register
  of trials, the forecast evaluation, the paired bootstrap and a second real
  run with every cost doubled.
- **`scripts/run_etf_strategies_comparison.py`** takes `--start` and `--end`,
  runs `SA11` when its estimator is installed (and names it as left out
  otherwise), and writes `quality_details.csv`. Its default period is
  unchanged, so the table of 2026-10-04 is reproduced by the same command;
  `SA11` holds cash there until its window is full, and the script says so.
  `quality_scores()` is unchanged; `quality_details()` takes the number of
  trials and their dispersion explicitly.
- **CI** installs both extras and fails if either is missing, so that the
  GARCH suite is executed and not skipped.
- Hypothesis `sa11_garch_vol_control` registered before the first run.
- **`scripts/write_strategy_reports.py`** writes one
  `strategy<CODE>_ResultsAndAnalysis_<DDMMYYYY>.md` per strategy from the
  study's exports: the global indicators, an analysis (measured stretches,
  then a written commentary read from `commentary.toml`) and the session by
  session history of the closes, the signals read, the weights and the value.
  The reports of 2026-10-10 are in `research/reports/2026-10-10/`.
- **Review of the analyses (2026-10-10).** The commentaries were rewritten
  after an independent review of commit `4e04eae`: positions are told by the
  dates, signals and weights the histories publish, each point says whether it
  is a measured fact or a reading, and causal claims nobody measured are gone
  or listed as open. The reports now give the day each drawdown's peak was
  reached again, months by sign (idle months apart), partial years, valuations
  and returns as two counts, the geometric relative return, the even split
  beside the fund held, and a report for each of the two references. The
  study gives an interval on the differences of QLIKE and says that `REFUTED`
  is the registered criteria not being met, not a proof of inferiority. No
  global figure changed.
- **Diagnostics the review left open.** `scripts/run_review_diagnostics.py`
  measures the result of each stay in the market (`SA1`, `SA4`, `SA9`), what
  filling at the next open was worth, `SA2` and `SA5` split against the even
  split of their funds, each exposure-moving rule beside a constant-weight
  control (new strategy `FixedWeights`), `SA10` without each rule and without
  its risk control, `SA6` against the EWMA control, and `ML1` beside a
  constant allocation with its announced sensitivities. All descriptive: none
  of these variants is a candidate. Written to
  `research/reports/2026-10-10/diagnostics_10102026.md`.
- **Result.** On 2021-04-01 to 2026-10-09 the hypothesis is refuted: `SA11`
  has the best variance forecast (QLIKE) and a net Sharpe ratio of 0.87,
  below `SA6` (0.90) and the EWMA control (0.93), with a deeper drawdown and
  2.5 times the costs. The simple rule is kept; `SA11` stays in the catalogue
  as a fixed reference.

### Audit 13 (strategies and performance), C01 to C04
- **C01.** Returns that are constant in theory have no Sharpe ratio: the
  report gives `None` and the bootstrap raises `UndefinedStatistic`, under
  `RETURN_STD_TOLERANCE`, now in `analytics/config.py` and shared by every
  figure that divides by a spread. It used to print 1.7e14.
- **C03.** `StrategyResult.reading()` hands the store to a read made after a
  run only while its digest is the run's, and raises `StoreChanged` otherwise.
  `benchmark()`, the figures of the exercise and study scripts, the ETF
  comparison and the export of ML1's decisions go through it, before writing.
- **C02.** `StrategyResult.weight_of()` is zero for a fund never held; the
  figures of a run that stayed in cash are written instead of failing.
- **C04. Records change, results do not.** A decision now records what it was
  taken among: `considered` counts the instruments whose signal was usable,
  whatever the rule answered, through `ctx.considering()` in the one-fund
  examples and the readable count of `SignalReader` in the SA rules; ML1 does
  the same. Orders, fills and P&L are identical. The field `considered` of a
  stored record is not: it was 0 on every day a rule answered cash, and is now
  0 only when no signal could be read, so "sessions with nothing to choose
  from" falls for every rule that stands aside by decision. A records file
  written before this change differs from one written after it on that field
  alone.

### History rewritten on 2026-10-02
- The 21 commits of 2026-09-20 that carried a `Co-Authored-By: Claude` line
  were rewritten without it, and the 89 commits after them with them: 110
  hashes changed, from `101f1e5` onwards. Trees, authors, dates and the rest of
  every message are identical, checked commit by commit.
- `docs/HISTORY_REWRITE_2026-10-02.md` maps each old hash to its new one.
  `research/registry.jsonl` is left as it was written: its 19 lines name
  `5eb5b07`, which is now `61a017c`, and their `run_id` was computed with the
  old hash. A run repeated on the new commit has another `run_id` and the same
  numbers.

### Study: the night against the session
- `analytics/segments.py` splits a close-to-close return into its night
  (previous close to open) and its day (open to close), adds them up and
  compounds the books that hold one segment only, gross and net of costs.
- `scripts/run_session_segments_study.py` runs it on `ETF_WORLD` (discovery)
  and on `ETF_SP500_PEA` before 2019-04-01 (validation), and draws the price
  above the profit and loss of the books. Hypothesis `session_segments` was
  written in `research/hypotheses.toml` before the first run, and is refuted:
  the night carries 92.5% of the log return on the discovery window and 47.2%
  on the validation one, and a night-only book loses 89% net of costs.

### Study: a trend rule that holds through a hedged panic
- `ReturnLevelCorrelationSignal` (`signals/cross_asset/correlation.py`): the
  correlation of a fund's log returns with the changes of a published series,
  over the last dates both hold. `SignalUnit.CORRELATION` is new.
- `RateRegimeTrend` (`strategies/examples/rate_regime_trend.py`): hold a fund
  above its 200-session average, and below it only while shares and the
  ten-year yield move together and the VIX is in a panic.
- `scripts/run_rate_regime_study.py` runs it against buy and hold and the plain
  trend rule on `ETF_WORLD`, then on the S&P 500 index from 1991 to 2018, a
  paper run on a copy of the registry in which the index is tradable.
  Hypothesis `rate_regime_trend` was written before the first run. On the
  validation window its net Sharpe is 0.404 against 0.393 for buy and hold, a
  difference of +0.011 with a 95% interval of [-0.238, +0.243]: met to the
  letter, and no evidence of anything. On `ETF_WORLD` it is below both.

### Figures: trades are crosses
- The buys and sells of the moving-average figures are a green and a red
  cross instead of two filled triangles, which hid the price under them.
  `docs/figures/golden_cross_moving_averages.png` is redrawn; no number moved.

### Exercise 1: the golden cross
- `GoldenCrossETF` (`strategies/examples/golden_cross_etf.py`), its runner
  `scripts/run_golden_cross_exercise.py`, and a README section on what the
  rule is, why it was tested and what its run shows.

### Exercise 2: the price against its moving average
- `MovingAverageBandETF` (`strategies/examples/moving_average_band.py`): buy
  one fund when its close passes above its 50-session average, sell it when it
  passes below. `buy_above` and `sell_below` are multiples of the average, both
  1.0 by default; two different levels leave a band inside which the book is
  kept as it is, as it is when the signal cannot be computed. It reads the
  existing `MovingAverageTrendSignal` on adjusted closes.
- `scripts/run_moving_average_band_exercise.py` runs it with the runner, costs,
  period and benchmark of exercise 1, and draws the close, its average, the
  levels and the trades (`moving_average_band.png`).

### Exercise 3: in above one average, out below another
- `MovingAverageEntryExitETF` (`strategies/examples/moving_average_entry_exit.py`):
  buy one fund when its close is above its 50-session average, sell it only
  when its close is below its 100-session one. The sale comes first: below the
  exit average nothing is bought, whatever the entry average says. Otherwise,
  and when either signal cannot be computed, the book is kept as it is.
- `scripts/run_moving_average_entry_exit_exercise.py` runs it with the runner,
  costs, period, benchmark and figure of exercise 1.

### Analytics: alpha, beta and information ratio
- `analytics.relative.RelativePerformanceStats`: regression alpha against the
  benchmark (per session and times `sessions_per_year`), beta, annualised
  active return, tracking error, information ratio and R squared, on simple
  per-session returns; `None` with a stable diagnostic code when the sample
  cannot identify a figure, never a zero or an infinity.
- `analytics.curves.aligned_equity_curves`: two curves on one period, ends
  trimmed, a session missing on one side inside it refused. `compare()` uses it
  instead of an intersection, which bridged a missing session with a
  multi-session return counted as one.
- `Comparison` gains `relative`, `benchmark_spec`, `book` and `relative_frame()`;
  `compare(..., book=)`; `PerformanceReport` gains `gross_comparison`,
  `net_comparison` and `relative_frame()`, and `of(..., benchmark=)` refuses a
  benchmark that does not cover the whole run. The runner passes the benchmark
  it already valued; `StrategyResult.report(benchmark=...)` builds an
  exploratory report without touching the kept one;
  `StrategyResult.relative_records()` exports the figures with their provenance.
- `run_baselines.py` prints a relative table (net book, against `ETF_WORLD`)
  after each table and writes `<run>_relative.csv` with `--records`; `vs world`
  keeps its meaning.
- A missing absolute figure in a comparison prints as a dash, not `nan`.
- No record changes: the 20 records of the readme suite are identical byte for
  byte to the last snapshot.

### Breaking
- `RealizedVolatilitySignal.annualization` has no default any more: it is a
  research convention (252 for XNYS, 255 for XPAR), and the default of 252
  disagreed with the 255 the Paris reports are annualised by. No committed
  strategy or suite builds one, so no record and no `run_id` moves.
- `quant_backtester.data.normalizer.bars_frame` (was `_bars_frame`) is public:
  it is the step every bar normalizer ends in, a new source's included.

### Added
- `quant_backtester.demo` and `scripts/demo.py`: two funds drawn from a seed on
  a synthetic calendar, written to a temporary store and run through the real
  reader, engine, execution model and report - a first backtest with nothing
  downloaded.
- `docs/DONNEES.md` (the data layer, adding an instrument or a source),
  `docs/FORMULES.md` (every formula of the code), `docs/OPERATIONS_SUR_TITRES.md`
  (what is and is not done with a corporate action), `docs/GLOSSAIRE.md`.

### Documentation
- `docs/ARCHITECTURE.md`: `backtest/runner.py` named as the one composition
  facade allowed to import upwards; `portfolio` works in weights and
  `execution` in quantities and lots; the ten reject reasons; the corporate
  action check before each open; every module, the delivered strategies, the
  scripts, the POSIX requirement and `pydoc` as the API reference.

### Removed
- The empty `data/raw/` and `data/processed/` of the first scaffold; the store
  lives under `market_data/`.

### Performance
- The reader prepares each series once per file version - contested sessions
  and missing values removed, sorted - and each instant only slices and
  filters it; corporate actions are sorted once per version of their table.
  The records of every suite are identical byte for byte.

### Research
- A kept run (`research.archive`): read back without recomputing, recomputable
  from a checked copy of the store it read; `run_baselines.py --keep DIR`.
- Hypotheses written in `research/hypotheses.toml` before their runs; verdicts
  as events beside the register; a paired block bootstrap of a strategy against
  its executable control, printed by the readme suite.
- Paper plans commit to a `contract_id`, log each session's whole economic
  state, advance only on committed code and only once a session is ready, and
  their journals are appended under a lock.
- `quant_backtester.research`: an append-only experiment register that counts
  every variant, rejected ones included, and only accepts committed code; paper
  plans fixed by fingerprint, whose logs are never rewritten.
- `research/PROTOCOL.md`; two paper plans starting 2026-10-01;
  `scripts/paper_trade.py`; `run_baselines.py --register`.

## 0.2.0 — 2026-09-26

The fixes of two audits of 2026-09-26: the first (A01–A18, decisions D1–D10)
and the audit of those fixes (R01–R11, decisions D11–D16). The figures of the
README are unchanged to the printed precision; the run records they come from
are archived with the state of the store that produced them.

### Migrating from 0.1.0

| 0.1.0 | 0.2.0 | What to do |
|---|---|---|
| Any platform with Python 3.12 | POSIX only: Linux, macOS, WSL | Run under WSL on Windows. The store is locked with `flock`. |
| `PriceBasis.TOTAL_RETURN` | `PriceBasis.ADJUSTED` | Rename. The series is an adjusted price (`1 - D / C_prev`), not a reinvested wealth. |
| `reader.total_return_history(...)` | `reader.adjusted_history(...)` | Rename. |
| `BenchmarkSpec(..., price_basis=PriceBasis.RAW)` | `BenchmarkSpec(..., basis=BenchmarkBasis.PRICE_RETURN)` | Migrate. A price-return benchmark now neutralises splits. |
| `BenchmarkSpec(..., price_basis=PriceBasis.TOTAL_RETURN)` | `basis=BenchmarkBasis.TOTAL_RETURN` (the default) | Migrate. Dividends are reinvested at the ex-date close. |
| `instruments.toml` entries | `history_basis` and `history_note` required | Declare both for every instrument, custom registries included. |
| `metadata/` | `known_gaps.toml` required | Commit one, empty if nothing is known. |
| `MarketDataUpdater(...)` | `known_gaps=` required | Pass `KnownGaps.from_toml(...)`. |
| `schedule.decision_sessions(sessions)` | `decision_sessions(sessions, following=...)` | Pass the calendar's next session, or `None` at the end of its coverage. |
| `StrategyResult(...)` built by hand | `data_state` required | Build results through `StrategyRunner`. |
| `RunQuality(...)` built by hand | `max_realised_weight` required | Build it with `RunQuality.of`. |
| `HistoryCoverage.complete` (ends only) | `spans_declared_window` (ends only); `complete` counts every session | Use the one you mean. |
| `BenchmarkCurve.equity` was a stored series | A new series on every read | Nothing to do; mutating it no longer changes the result. |
| `ctx.keep_and_buy({name: weight})` | `ctx.keep_and_buy({name: share of cash})` | The values are now shares of the cash at the next open. |
| `clean/vintages/*.parquet` without `withdrawn` | Refused with `StoreFormatError` | Rebuild from `raw/` (`--rebuild --only <id>`). |
| A session only a check source serves | Not served; reported `SECONDARY_ONLY_SESSION` | Nothing to do; the checked series covers the primary's sessions. |
| The table's `trades` column | `rebal.` and `fills` | Read `rebal.` as sessions traded, `fills` as orders done. |

### Data and storage
- An infinite price, volume, level or action value is refused (A11).
- A merged bar is validated, and a broken merge refuses the whole promotion (A03).
- A check source confirms the primary's sessions and adds none (A06, D8).
- One writer holds the store (`flock`); a second gets `StoreBusy`; opening the store never deletes live work (A02).
- A run reads a complete generation, finishing an interrupted commit first (R03, D14).
- A rebuild is one transaction and decides what to replay under the lock (A16, R04).
- A promotion that finds an error is refused whole, journal of applied fetches included (R09).
- The stored action table is validated, not only the fetch; a split and a distribution on one ex-date are refused (D2, R08).
- A vintage that withdraws an observation is stored as a withdrawal (A09); vintage archives are found by every helper (A10).
- Coverage counts every session inside the span, contested sessions apart, and reviewed gaps apart (A12).
- Older formats are named: an older commit manifest is finished; an older clean file raises `StoreFormatError` (R11, D16).
- Every instrument declares its `history_basis` (D10); `known_gaps.toml` records reviewed gaps, which are never filled.

### Results
- The benchmark is a wealth chained from raw closes over its own sessions, with actions counted when known (A01, R02, D1, D13).
- A benchmark is not carried past its delisting (A15, D7).
- A run pins the digest of the store and of the registries it was handed; `run_id` identifies the whole experiment; a later comparison on a changed store raises `StoreChanged` (A05, R07, D15).
- The kept benchmark cannot be rewritten through a series it hands out (R06).
- The market view answers an absence instead of raising (A04).
- The recorded configuration holds the whole statistical convention (A13).

### Strategies and schedules
- Buy and hold completes its basket with the cash at the next open, then keeps it (A07, R05, D5, D12).
- A week or a month ends on the market's calendar, not at the run's end, and a run may end on the last covered session (A18, R10).
- The mutation guard is documented for what it checks: the declared definition (A14).

### Reports
- The report states its assumptions: fill model `OPEN_AUCTION_NOTIONAL`, what gross is, what cash earns, what limits cap, how long a decision lives, and the history basis of what was read. It also reports the largest weight held (section 5, D4, D6, D9).
- The table counts rebalancings and fills (A17). A comparison says its benchmark is a yardstick.
