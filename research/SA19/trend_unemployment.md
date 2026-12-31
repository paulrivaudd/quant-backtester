# SA19: a trend filter that waits for unemployment to rise: frozen design

Written 2026-12-31, before the unemployment vintages were acquired and before
any level, average, signal or return of this rule was computed. Every
parameter is in [trend_unemployment.toml](trend_unemployment.toml); this file
says why. Changing either after the first run is a new hypothesis.

## The question

The owner wants a strategy that can end up in a PEA. SA18's trend filter failed
on technology: 85 switches, and behind the asset it timed in four periods out
of five ([study](../../results/SA18/trend_long_history/study.md)). A trend
filter pays for its false exits.

**Does leaving the stock market only when its trend is down and unemployment is
rising beat holding the market, and beat the same trend filter alone, net of
costs?**

The economic reason: the long declines worth avoiding tend to come with
recessions, and unemployment rises early in a recession. Falls outside a
recession tend to be short, and a filter that sells them buys back higher.

## What this test cannot be

- **The rule is published.** It is the "Growth-Trend Timing" of Philosophical
  Economics ([January 2016](https://www.philosophicaleconomics.com/?p=6785),
  [February 2016](https://www.philosophicaleconomics.com/?p=7644)). Its author
  picked unemployment as the best of seven inputs on 1930-2016 data, which
  contain almost all of this window, and reports that it beats buy and hold by
  over 150 basis points a year. He also ran it on unrevised data from 1961. A
  good result here is replication, with an upward bias.
- **It rests on very few events.** The same author counts about five large
  declines where leaving paid, 1929 and 1937 among them. That leaves about
  three in this window. 688 months are not 688 independent tests.
- **It is one country, the one that did best.** Newfound Research found the
  idea mixed abroad, and harmful in Italy
  ([notes](https://blog.thinknewfound.com/tag/gtt/)).
- **Part of the answer is known.** The market's own figures by regime are in
  SA17's [mechanism study](../../results/SA17/mechanism/study.md): 13.5% a year
  and a drawdown of -46.5% over 1970-1999, 5.8% and -50.3% over 2000-2017. No
  timing rule has been read on this market series in this project.

## Series

| Role | Series | Known limit |
| --- | --- | --- |
| Market | US market total return, `Mkt-RF + RF` of the French factor file, in SA16's archive, unchanged | `RESTATED`. Not a fund; in dollars |
| Bills | One-month Treasury bill of the same file | A euro money-market fund in a PEA earns another rate |
| Unemployment | `UNRATE`, one ALFRED vintage per month end | To acquire; see below |

**Why the market and not technology.** A World and an S&P 500 fund can be held
in a PEA and are already in the registry (`ETF_WORLD`, `ETF_SP500_PEA`).
SA16's technology fund and gold are not known to be eligible.

**Unemployment is read as it was published.** At the end of month *t* the rule
reads the vintage in force on the last calendar day of *t*. Its latest
observation is month *t-1*, published early in *t*. All twelve observations of
the average come from that same vintage. A vintage whose latest observation is
not *t-1*, or that lacks one of the twelve, stops the run: nothing is filled
and no revised value stands in.

The window starts with the March 1961 vintage because the author reports no
unrevised data before it. That was not checked at the source: ALFRED is not
reachable from where this was written. If the acquisition shows otherwise, the
window is amended before any return is computed.

**Amended 2026-12-31, once the vintages could be read and before any signal or
return was computed.**

- The March 1961 vintage exists at ALFRED, and so does one for each of the 688
  decisions. The window stands.
- Seven vintages already hold month *t* itself, published in its last days:
  May and August 1961, January, May and October 1962, January and October 1963.
  The text above would have stopped the run on them. That rate is left unread
  and the rule reads *t-1*, as everywhere else: one lag for every decision, the
  more cautious of the two choices. It can only matter in those seven months.
- ALFRED serves at most twelve vintages a request and drops the others in
  silence. The acquisition asks for twelve and refuses a file that does not
  hold exactly the vintages it asked for.

## The rule

At the end of each month *t*:

1. **trend down**: the market's total-return level is not strictly above the
   simple average of its last ten month-end levels, *t* included;
2. **unemployment up**: the latest rate is strictly above the simple average of
   the last twelve observations, itself included. The rates have one decimal:
   the comparison is made on exact tenths, so a tie is a tie;
3. if both are true, hold Treasury bills over *t+1*; otherwise hold the market.

The book is wholly in one or the other. No leverage, no short. Ten and twelve
months are the published values; no other was tried first.

**Costs.** 20 basis points of the book per switch: in a PEA a switch is two
orders, a fund sold and a fund bought, at the project's 10 basis points each.
SA18 charged one leg only. A second run doubles the rate.

**Not modelled**: the decision and the trade share the month-end close, fund
fees, the dollar, and dividend withholding.

## Books

| Book | Role |
| --- | --- |
| `SA19_TREND_UNEMPLOYMENT` | Candidate |
| `MARKET_BUY_HOLD` | Reference: the market held throughout |
| `TREND_ONLY` | Reference: the same filter without unemployment, same costs |

Being out of the market part of the time lowers the drawdown by itself. The
Sharpe comparison with the market held covers this: a constant mix of the
market and bills has the market's Sharpe ratio, whatever its share.

## Measures and reading

Net of costs on 1961-04 to 2018-07 (688 months): CAGR, volatility, Sharpe ratio
of returns in excess of the bill, maximum drawdown; gross beside net. Number of
switches and of exits, share of months invested, and every exit with its dates
and what it brought or cost against holding.

The candidate **beats** a reference when its net CAGR and net Sharpe are both
higher and its maximum drawdown is at most 2 points deeper: the criterion of
the earlier long-history tests. Against each reference:

- `NOT_SUPPORTED` if that fails at declared costs;
- `SUPPORTED_RETROSPECTIVE` if it holds at declared and doubled costs, the
  Sharpe difference has a Holm-adjusted p-value below 0.05 (paired stationary
  bootstrap, 10,000 draws, mean block 12 months, seed 20261231, two references
  in the family), **and** it still holds, at declared costs, with the
  candidate's most profitable exit undone;
- `UNCERTAIN` otherwise.

The most profitable exit is the uninterrupted stay in bills with the highest
compounded return relative to the market, net of its switches. Undoing it means
holding the market through it and not paying its switches.

**The hypothesis takes the worse of its two readings.** Beating the market but
not the trend filter alone would mean unemployment adds nothing. Beating the
filter but not the market would mean there is nothing to trade.

## Reported, deciding nothing

- Averages of 8 and 12 months for the trend, 9 and 15 for unemployment, one
  moved at a time.
- The rule on today's revised unemployment series: how much look-ahead the
  vintages remove.
- The criterion from nine later start dates, 1965 to 2005.
- Bootstrap blocks of 6 and 24 months; six regimes.

That is six configurations of the rule: the frozen one and five variants. All
are published, and none can replace it.

**The months from 2018-08 on are not run.** The project has examined them, so
they could neither confirm nor refute.

## Prediction, written before the run

- In the market 80 to 92% of months; 8 to 20 exits, against 35 to 55 for the
  trend filter alone.
- Maximum drawdown between -25% and -40%, against about -50% for the market.
- Net CAGR 0 to 1.5 points above the market held; net Sharpe 0.05 to 0.15
  higher, not significant (Holm p above 0.05).
- Against the trend filter alone: a higher CAGR, by 0.5 to 2 points, and a
  Sharpe within 0.10 of it on either side.
- With the best exit undone, the lead over the market disappears or nearly so.
- **Reading: `UNCERTAIN` against the market held, `UNCERTAIN` or
  `NOT_SUPPORTED` against the trend filter alone. Not
  `SUPPORTED_RETROSPECTIVE`.**

SA18's prediction and that of SA16's levered test were both too favourable.
This one leans on a published result and may be too.

## What a result would lead to

- `NOT_SUPPORTED`: the idea stops here. No other indicator is tried in its
  place under this hypothesis.
- `UNCERTAIN`: no evidence to put money on. A paper run is possible, and is a
  separate decision.
- `SUPPORTED_RETROSPECTIVE`: a second hypothesis, on PEA funds in euros through
  the project's engine, then a paper run read after 252 sessions.

In the last two cases the book to beat is the one that already fits a PEA and
leads the project's common ranking: half World, half S&P 500, rebalanced
([case study](../../docs/CASE_STUDY.md)).

## Before the run

1. The owner reads and accepts this design; it is committed before anything
   below.
2. The vintages are acquired, archived under `runs/` and their hashes committed
   in `research/SA19/unemployment_inputs.json`. Coverage is checked without
   computing a signal. Done on 2026-12-31: 59 files, 688 vintages.
3. The code and its tests are written on synthetic data, the look-ahead guard
   included.
4. One run, on the owner's machine: the French archive exists only there.
