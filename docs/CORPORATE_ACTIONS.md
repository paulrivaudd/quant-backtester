# Corporate actions

State on 2026-12-30. This document says what the project does with a corporate
action at each layer, and above all what it **does not do yet**. The
architecture is in [ARCHITECTURE.md](ARCHITECTURE.md), the formulas in
[FORMULAS.md](FORMULAS.md).

## 1. What a corporate action is, and why it is dangerous

A corporate action changes a holder's securities, entitlements or cash flows.
The price then moves mechanically, without anyone having gained or lost as
much. A 2:1 split halves the price, but the holder has twice as many shares. A
dividend lowers the price by its amount, but the holder receives that amount
in cash.

Read on a raw series, a corporate action looks like a market move: a −50%
crash for a 2:1 split, a 2% fall for a 2% dividend. A momentum, a drawdown or
a return computed across it is wrong.

There are four distinct dates: the **announcement** (the event becomes
public), the **ex-date** (the security trades without the entitlement), the
**record date** (who is a holder) and the **payment date** (the cash or the
securities arrive). The project knows only the ex-date: Yahoo provides nothing
else.

## 2. The stored types

`data/schemas.py`, `ActionType`. The `value` column means something different
depending on the type:

| Type | `value` | Adjustment of prices before the ex-date |
|---|---|---|
| `SPLIT` | ratio: 4.0 for a 4:1, 0.125 for a 1:8 reverse split | divided by the ratio |
| `DIVIDEND` | gross amount per share, in the instrument's currency | multiplied by `1 − D / C_prev` |
| `SPIN_OFF` | price adjustment factor | divided by the factor, like a split, but **no share was multiplied** |
| `SPECIAL_DIVIDEND` | gross amount of an exceptional distribution | like a dividend |

`C_prev` is the raw close of the session before the ex-date.

Yahoo does not tell these cases apart. It codes a spin-off as a fractional
split (GE 1.281 on 2023-01-04 for GE HealthCare) and an exceptional dividend as
an ordinary one (COST 15.00 on 2023-12-27). Only a **reviewed correction**
committed in `market_data/metadata/corporate_actions.toml` requalifies an event
(`data/corporate_actions.py`). A correction can only rename `SPLIT` to
`SPIN_OFF` or `DIVIDEND` to `SPECIAL_DIVIDEND`. Both types of a pair adjust the
price in the same way, so a correction never moves a stored series. It only
changes what the layers above are allowed to read in it.

A correction is not point in time: it applies to the whole history from the day
it is written. **The corrected type is therefore not usable as a predictive
variable.** The file is empty today: SP500 and VIX are indices, the ETFs are
accumulating and the rates distribute nothing.

## 3. What each layer does

### `data`: ingestion and checks

- Yahoo: splits and dividends are downloaded separately and stored in their own
  table. Even with `auto_adjust=False`, Yahoo divides every price before a split
  by its ratio and multiplies the volume. The frame is archived as served, with
  the splits Yahoo reports at that moment beside it, and the normalizer undoes
  the division: price times the ratios of all later splits, volume divided by
  them. A session keeps the prices it traded at, whichever side of the split it
  was fetched on.
  - A rebuilt price is a float32, as Yahoo serves them. With a ratio that is not
    a power of two it may be the float32 next to the stored one: an update of
    the days around a split then reports a few `VALUE_REVISED` warnings of a
    relative 1.2e-7, and the stored values win as always.
  - The volume before a **reverse** split is only approximate: Yahoo has already
    rounded the reduced one.
  - The bars are **refused** when nothing shows that Yahoo restated them: its
    closes on both sides of the ex-date must be continuous. That covers a split
    listed before the prices are restated, an ex-date that has not traded yet,
    and a ratio between 1/1.2 and 1.2, too small to tell from an ordinary move.
    An update then stores nothing and catches up once Yahoo is consistent.
  - A split Yahoo does not report is stopped one step later. If Yahoo restates
    the past without a word, the overlap of the next update shows it
    (`SERIES_REBASED`). If it leaves the past as it was, the fall is refused as a
    split-sized move that no action explains (below).
  - `scripts/check_yahoo_splits.py` compares the rebuilt closes of a fund with
    the ones Euronext published, over about two years, and writes nothing.
    Checked on 2026-12-30 on LQQ, split 1:200 on 2026-07-09.
- Euronext: the export is asked with `adjusted=N`. Left empty, as it was until
  2026-12-30, the parameter returns prices divided for the splits: a session of before a
  split, first fetched after it, would have contradicted Yahoo's raw price and
  been served as a hole.
- The validator refuses (`ERROR`):
  - a duplicate action on the same day;
  - **a split and a distribution on the same ex-date** (`SPLIT_WITH_DISTRIBUTION`,
    decision D2): it is not known whether the amount is per share before or
    after the split;
  - a ratio ≤ 0 or equal to 1;
  - a dividend ≤ 0;
  - a distribution on a unit declared `ACCUMULATING` (`UNEXPECTED_DISTRIBUTION`).
- **A split-sized move that no action explains is refused**
  (`UNEXPLAINED_SPLIT_MOVE`, since 2026-12-30), on an ETF or a stock. A split
  the provider does not report, or reports late, otherwise enters the store as a
  crash, and a book holding the fund records a loss that nobody made.
  - The price of each session is compared with the previous one, after applying
    the actions whose ex-date falls between the two. What is left must stay
    between a fall of 25% and a rise of 33%. A split with the wrong ratio, or
    one the prices do not show, is therefore refused too.
  - What is judged is the series **as it would be stored**, not the fetch: a
    jump between the stored bars and the new ones is seen. An update judges only
    the sessions it brings; `rebuild_clean` judges the whole series.
  - Nothing of the fetch is stored. The raw answer is archived, the paper run
    waits, and the next update tries again: it goes through once the provider
    reports the split and serves the bars that go with it.
  - **A real crash of that size is blocked too**, until a review says the market
    made it. The refusal gives the two prices to copy into
    `metadata/corporate_actions.toml`, and the review holds for these two prices
    only:

    ```toml
    [[market_move]]
    instrument_id = "SOME_FUND"
    session_date = 2027-03-15
    from_price = 100.0
    to_price = 70.0
    reason = "Trading resumed after a suspension; the issuer announced no split"
    ```

    The paper store keeps its own metadata: adopt the review there with
    `scripts/paper_update_store.py --adopt-metadata "why"`.
  - Not seen: a split smaller than 4:3 (5:4, 6:5), which looks like a market
    move, and the net asset values stored as published levels.
- **An action reported late is named, not stored** (`ACTION_NOT_STORED`, a
  warning, since 2026-12-31). An update stores only the actions of the range it
  asks for: the overlap, five sessions back, and the new sessions. Yahoo sometimes adds a
  dividend after its ex-date has left that range: the ones of 2026-12-01 on IEF
  and HYG were not in its answer of 2026-12-06, and were in the one of
  2026-12-30.
  - Every fetch compares the whole answer, which Yahoo always sends, with the
    store, and names each action inside the stored history that is missing. Until
    it is stored, the adjusted prices before its ex-date ignore it.
  - It is a warning because the bars are right: the update goes on, and both
    update scripts print it at every run.
  - It is not added on its own: that would change adjusted prices already read by
    a study. To add it, fetch a range that holds the date:
    `scripts/update_market_data.py --archive --only ID`. The action is then
    readable from the open of its ex-date, as if it had been known on time. The
    paper store has no such command: adding an action there is a decision to
    take, since it may change what a plan decided on a logged session.
  - Not seen: an **amount** Yahoo changes, or an action it withdraws, once the
    ex-date has left the overlap. `rebuild_clean` does not repeat the warning.
- `distribution_policy` (`DISTRIBUTING` / `ACCUMULATING`) says whether an empty
  dividend feed is normal or a gap.

### `data`: reading

- An action is **available at the open of its ex-date**, at the same time as
  the first price it affects. The execution reader of the ex-date sees the open
  already adjusted *and* the action. The reader of the evening before sees
  neither. Neither of them shows a false jump.
- `PointInTimeReader.adjusted_history` adjusts going back in time, with only the
  actions known at the instant. The factors multiply. An action still in the
  future does not change the window. A factor ≤ 0 raises an error.

### `signals`

`PriceBasis.ADJUSTED` reads `adjusted_history`. It is an **adjusted price**, not
reinvested wealth: on the ex-day, the return read is `C_ex / (C_prev − D) − 1`,
not `(C_ex + D) / C_prev − 1`. With `C_prev = 100`, `D = 2` and `C_ex = 101`,
the signal reads 101/98 − 1 = 3.06%, while the holder gained 103/100 − 1 = 3%.
A signal needs the first number: the second waits for a close it has not seen
yet. `PriceBasis.RAW` reads the quotation as it is. A signal on `RAW` whose
window crosses a corporate action measures the corporate action.

### `backtest`: the book

**A split of a held position is booked; any other corporate action on one stops
the run.** Before the orders of each session, `BacktestEngine._book_splits`
looks at the actions that took effect since the previous valuation.

A split of ratio `r`:

- multiplies the quantity by `r` and divides the average cost by `r`. No cash
  moves, no order is sent, no cost is charged;
- **what is left below a whole lot is paid in cash at the first opening price
  printed from the ex-date on**, before that session's orders, with no
  commission, spread or slippage (user decision of 2026-12-30). The same amount
  enters the net and the gross book. If the open of the ex-date is missing, the
  fraction stays in the book, valued with the rest, and the line is not traded
  (`INVALID_QUANTITY`) until an open prints. An instrument without a
  `quantity_step` has no fraction to pay;
- restates in the new units every older price the run still needs: the last
  known price, a stale close at the valuation, and the decision closes that
  `Sizing.AT_DECISION` fixes quantities on. That last one also applies to a
  fund about to be bought: the amount invested is the one that was decided.

The `BacktestRecord` keeps both events (`splits`, `fractions_paid`), the
contribution by instrument counts the fraction paid, and a paper log writes
them under `corporate_actions` on the session concerned, and on no other.

This is a convention, not what a broker does: a real account receives its
fraction days later, at a price set by the issuer or the intermediary, and
sometimes with a fee.

The run stops with `UnsupportedCorporateAction`:

- on a dividend, ordinary or special, or a spin-off, **even if the strategy was
  about to sell at that open**, because the sale would take place after the
  event;
- on a split and a distribution in the same interval (decision D2 on one day);
- on a split learnt after the first price it affects: after the session's
  orders (a venue that opens later than the run's execution instant), or on a
  later session. The book was then valued, or traded, in the wrong units.
  Before 2026-12-30, an action learnt between the execution and the valuation
  passed unseen.

No published run is concerned: the funds traded are accumulating and none has
split.

**In the paper run**, the store follows Yahoo, whose bars are rebuilt across a
split (see above). While Yahoo is not consistent about it, the sessions wait,
unlogged, and are caught up afterwards. The same holds for a split Yahoo has not
reported: its fall is refused, and the book never values the position at the
split price with the old quantity.

### `backtest` and `analytics`: the benchmark

`value_benchmark` and `session_growth` value a unit held without costs, in
fractions of shares:

- **split**: the number of shares is multiplied by the ratio;
- **dividend**, ordinary or special, under `BenchmarkBasis.TOTAL_RETURN`: the
  amount is paid on each share held at the ex-date, then reinvested at the
  close of that session. Under `PRICE_RETURN`, it is ignored;
- an action known late is counted at the first step where it is known;
- **spin-off: refused**. The benchmark cannot value what was distributed, and
  does not treat a spin-off as a split (decision D3);
- **split and distribution on the same day: refused** (decision D2).

## 4. What is not handled

- The accounting of a dividend or a spin-off on a held position: the run stops
  (see §3).
- The receivable between the ex-date and the payment, and the payment delay.
- Taxation: withholding tax, the PEA regime.
- The delivery of a spin-off's shares, the exchange of a merger, the exercise
  or sale of a preferential subscription right.
- The delay and the actual price at which a broker settles split fractions.
- The redemption at delisting. A delisted security stops the run
  (`UnvaluablePosition`) and the benchmark, without an invented liquidation
  price.
- A split the provider **never** reports: its bars are refused for good, since no
  committed file can declare a missing split yet.
- A history of announcements: the catalogue does not know the announcement
  date, and it is not a tradable feed before the ex-date.
- Survivorship bias at the data level: Yahoo serves nothing for a delisted
  security (TWTR, SIVB, CELG). A universe must be declared date by date, and the
  raw series archived before the delisting.

## 5. To extend it (batch G, C05 of the archive audit 9)

Splits are done (2026-12-30). Dividends wait for two **user decisions**: the
payment delay and the treatment of withholding tax in a PEA. The method:

1. a typed and dated event per corporate action, with its units before and
   after;
2. the book updates the quantities and the average cost at the open of the
   ex-date (done for splits);
3. a dividend becomes a **receivable** on the ex-date, then cash on payment.
   Both movements are recorded in the `BacktestRecord`;
4. a **wealth conservation** test with no market move: 10 shares at 100 before
   a 2:1 split become 20 shares at 50, that is 1,000 in both cases (done,
   `tests/backtest/test_splits.py`);
5. the same test for a dividend: the book's wealth on the ex-date, receivable
   included, does not change when the price falls by the amount.

## 6. Corporate actions as a source of signal

Out of scope today. For the record:

- **cleaning a signal**: that is the role of `ADJUSTED`. A base adjusted today
  may still contain corrections unknown at the decision date;
- **event signal**: it needs an **announcement** timestamp, which we do not
  have. An ex-date known after the fact is not one;
- **merger arbitrage**: a target at 48, an offer at 50, a return to 35 if it
  fails. The expected gain is `15p − 13`, so `p > 13/15` is needed before fees
  and carry. It is not free money, and the project has neither these
  probabilities nor the exchange mechanics.
