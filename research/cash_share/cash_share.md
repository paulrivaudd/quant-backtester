# What a fixed money-market share costs, and what it spares: frozen design

Written 2026-12-31, before any book of this page was run. Every parameter is
in [cash_share.toml](cash_share.toml). Changing either file after the first run
is a new hypothesis.

## The question

The owner considers holding half World (CW8), half S&P 500 (ESE) in a PEA. How
much return does a fixed 10, 20 or 30% in a money-market fund give up, and how
much shallower are the falls?

This is a choice of risk, not a strategy. Nothing is timed, no share is
selected, and no result here says which share is right. It is registered all
the same: the protocol asks for a written hypothesis before any run that
answers a research question.

## The hypothesis

**A fixed money-market share only scales the risk down.** With a share *c*:

- the maximum drawdown is close to `1 - (1 - D)^(1 - c)`, *D* being the
  drawdown without money market;
- the Sharpe ratio of returns in excess of the money market does not move.

In plain words, the falls shrink about in proportion, return is paid for it,
and there is no free gain. If this fails, the share does something else and the
simple reading "less equity, less risk" would mislead.

## Two series, because neither is enough

**The funds, 2018-08-01 to 2026-10-30, in euros.** The project's engine, SA16's
frozen store, whole shares, declared costs. The whole period has already been
examined: it is not out of sample. It was a very good period for equities,
with one deep and short fall, so it overstates what the share costs and
understates what it spares.

**The US market and Treasury bills, 1926-07 to 2018-07, monthly, in dollars.**
The French factor file of SA16's archive, already used by SA19. It holds 1929,
1973, 2000 and 2008. It is one country, the one that did best, before fund fees
and taxes; it is not CW8, ESE or the euro. Months from 2018-08 on are not run on it.

## The money-market fund

`ETF_MONETARY_EUR` (XEON, Xetra) is the history used. **It is not eligible to a
PEA.** The funds that are have no usable history:

| Fund | ISIN | Fee | Why its own history is not used |
| --- | --- | ---: | --- |
| BNP Paribas Easy EUR Overnight PEA (OVNI) | LU3215541056 | 0.05% | Launched 2026-03-30 |
| Amundi PEA Euro Court Terme (OBLI) | FR0013346681 | 0.25% | A euro government bond fund until 2024-10-17: it lost 19% in 2022 |
| iShares EUR Short Term Swap PEA (EPEA) | IE000I4R3252 | 0.20% | Launched 2025-12 |

Sources, read 2026-12-31: [list with the issuers' eligibility statements](https://dcatracker.fr/etf-eligibles-pea),
[Amundi factsheet](https://www.amundietf.fr/pdfDocuments/monthly-factsheet/FR0013346681/FRA/FRA/INSTITUTIONNEL/ETF),
[Amundi notice of 2024-09-16](https://amundietf.fr/pdfDocuments/noticetoshareholders_fr0013346681_fra_fra_20240916.pdf),
[broker page of OVNI](https://bourse.fortuneo.fr/trackers/cours-bnp-paribas-easy-eur-overnight-pea-ucits-etf-acc-OVNI-LU3215541056-23).

XEON tracks the euro short-term rate plus 0.085% for a 0.10% fee
([profile](https://www.justetf.com/en/etf-profile.html?isin=LU0290358497)); the
three above track that rate flat, less their fee. The gap is 0.04 to 0.24
points a year on the money-market part, so at most 0.07 points on a book holding
30% of it. It is stated, not modelled.

## The books

Equities in equal halves, `(1 - c) / 2` each, and `c` in the money market, for
`c` = 0, 10, 20 and 30%. The same rule for all four, so that only the share
differs: decided every session at 23:00 Paris, back to target when a weight is
3 points away or more, executed at the next open. This is the project's
`FixedWeights` control. The common ranking's "50/50 rebalanced" goes back to
equal parts at every session; it is another book and its published figures do
not change.

On the long series: the market and the bill, checked at each month end with the
same band, 10 basis points of traded value one way, the first purchase free.

Costs are doubled in a second real run of every book. Four configurations are
run, and all are published.

## What is reported

- Per share and series: CAGR net and gross, volatility, Sharpe ratio in excess
  of the money market, maximum drawdown with its dates of peak, trough and
  recovery, worst twelve months, worst calendar year, net CAGR at doubled costs,
  costs and number of trading days.
- The return given up against `c` = 0, and what EUR 10,000 becomes.
- Start dates: the funds' books re-read from five later sessions; on the long
  series, the return given up over every ten-year window and four regimes.

There is no bootstrap: nothing is selected, and no claim that a share beats
another is made.

## The reading

Per series, at declared costs: `NOT_SUPPORTED` if, for any share, the maximum
drawdown is more than 3 points from the formula, or the Sharpe ratio more than
0.05 from the one without money market. `SUPPORTED_RETROSPECTIVE` if neither
happens, at declared and doubled costs. `UNCERTAIN` if it holds at declared
costs only. The hypothesis takes the worse of its two readings.

## Prediction, written before the run

- Funds: 0.9 to 1.3 points of CAGR given up per 10 points of share. Maximum
  drawdown of -31% to -36% without money market, near -23% to -27% at 30%.
- Long series: 0.4 to 0.7 points of CAGR given up per 10 points of share.
  Maximum drawdown of about -84% without money market, still near -70% at 30%.
- **Reading: `SUPPORTED_RETROSPECTIVE` on both.** The margin is thin on
  1929-1932, where rebalancing into a volatile fall moves the book away from the
  formula.

## Not modelled

The size of the owner's account (EUR 100,000 here, as everywhere in the
project; whole shares weigh more on a small one), regular contributions, the
broker's actual fees, taxes on withdrawal, and any change of law on swap-based
funds in a PEA.

## Before the run

This file, the configuration and the hypothesis are committed before the code.
The run takes place once, on the owner's machine: neither series is in git. It
refuses a store whose digest is not the one SA16's study recorded, and a French
file that does not hash to its committed record.
