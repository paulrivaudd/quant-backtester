"""A split of a held position: more shares, the same wealth, and no trade.

The reference in most tests is the twin market: the same fund, had it not
split. Its prices are the ones of the split fund with every price from the
ex-date on multiplied back, so a holder must be worth the same on every
session in both, whatever the strategy and the way orders are sized.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from quant_backtester.analytics.contribution import InstrumentAttribution
from quant_backtester.backtest.config import BacktestConfig
from quant_backtester.backtest.context import StrategyContext
from quant_backtester.backtest.corporate_actions import FractionPaid, SplitBooked
from quant_backtester.backtest.engine import BacktestEngine, UnsupportedCorporateAction
from quant_backtester.backtest.result import BacktestResult
from quant_backtester.backtest.schedule import EverySession
from quant_backtester.backtest.timetable import BacktestTimetable
from quant_backtester.data.calendars import CalendarRegistry
from quant_backtester.data.instruments import InstrumentRegistry
from quant_backtester.data.reader import MarketDataReader
from quant_backtester.data.repository import MarketDataRepository
from quant_backtester.data.schemas import ActionType, BarField
from quant_backtester.execution.costs import CostModel
from quant_backtester.execution.fills import ExecutionRejectReason
from quant_backtester.execution.model import ExecutionModel, Sizing
from quant_backtester.portfolio.targets import TargetAllocation
from quant_backtester.research.references import BuyAndHold
from quant_backtester.strategies.base import Strategy

EX_DATE = date(2026, 9, 11)
START, END = date(2026, 9, 9), date(2026, 9, 14)
PARIS = ZoneInfo("Europe/Paris")
CHARGED = CostModel(commission_rate=0.001, half_spread_rate=0.0005, slippage_rate=0.0005)

Actions = Sequence[tuple[str, ActionType, date, float, datetime]]
Run = Callable[..., BacktestResult]


def at_open(day: date) -> datetime:
    """Return the Paris open of a session, when an action of that ex-date is known."""
    return datetime(day.year, day.month, day.day, 9, 0, tzinfo=PARIS)


def split_of(ratio: float, instrument_id: str = "ETF_EU", ex_date: date = EX_DATE) -> Actions:
    """Return one split, known at the open of its ex-date."""
    return [(instrument_id, ActionType.SPLIT, ex_date, ratio, at_open(ex_date))]


def after_split(
    prices: Mapping[date, float], ratio: float, ex_date: date = EX_DATE
) -> dict[date, float]:
    """Return the raw prices of a fund that splits, from those of its unsplit twin."""
    return {day: price / ratio if day >= ex_date else price for day, price in prices.items()}


@dataclass(frozen=True, slots=True)
class FixedWeights(Strategy):
    """Ask for the same weights at every decision, so the book is rebalanced at every open."""

    weights: Mapping[str, float]
    strategy_id: str = "fixed"

    def decide(self, ctx: StrategyContext) -> TargetAllocation:
        """Return the fixed target."""
        return TargetAllocation(as_of=ctx.as_of, weights=dict(self.weights))


@pytest.fixture
def run(
    repository: MarketDataRepository,
    instruments: InstrumentRegistry,
    calendars: CalendarRegistry,
    make_bars: Callable[..., pd.DataFrame],
    make_actions: Callable[..., pd.DataFrame],
) -> Run:
    """Return a function that writes a market and runs a strategy over it."""

    def build(
        prices: Mapping[str, Mapping[date, float]],
        actions: Actions = (),
        *,
        strategy: Strategy | None = None,
        step: float | None = 1.0,
        opens: Mapping[date, float] | None = None,
        contested: Mapping[date, Sequence[BarField]] | None = None,
        sizing: Sizing = Sizing.AT_AUCTION,
        costs: CostModel | None = None,
        cash: float = 1_000.0,
        start: date = START,
        end: date = END,
        execution_time: time = time(9, 1),
    ) -> BacktestResult:
        registry = InstrumentRegistry(
            [replace(item, quantity_step=step) if item.tradable else item for item in instruments]
        )
        for name, series in prices.items():
            calendar = calendars.get(registry.get(name).calendar_id or "")
            frame = make_bars(name, calendar, series, contested=contested)
            for day, price in (opens or {}).items():
                frame.loc[frame["session_date"] == day, "open"] = price
            repository.save_checked_bars(name, frame)
        repository.save_corporate_actions(make_actions(actions))
        return BacktestEngine(
            reader=MarketDataReader(
                repository=repository,
                instruments=registry,
                calendars=calendars,
                reference_calendar_id="XPAR",
            ),
            calendars=calendars,
            strategy=strategy or BuyAndHold(instruments=tuple(prices)),
            universe=tuple(prices),
            config=BacktestConfig(
                start=start,
                end=end,
                initial_cash=cash,
                base_currency=registry.get(next(iter(prices))).currency,
                reference_calendar="XPAR",
                schedule=EverySession(),
                timetable=BacktestTimetable(execution_time=execution_time),
            ),
            execution=ExecutionModel(costs=costs or CostModel(), sizing=sizing),
        ).run()

    return build


def flat(sessions: Sequence[date], price: float = 100.0) -> dict[date, float]:
    """Return the same price on every session."""
    return dict.fromkeys(sessions, price)


# -- the arithmetic ---------------------------------------------------------------------


def test_ten_shares_at_a_hundred_become_twenty_at_fifty(
    run: Run, sessions: tuple[date, ...]
) -> None:
    """The conservation of wealth, on numbers anyone can check."""
    result = run({"ETF_EU": after_split(flat(sessions), 2.0)}, split_of(2.0))

    before, on_the_day = result.records[1], result.records[2]
    assert before.quantities["ETF_EU"] == 10.0
    assert on_the_day.quantities["ETF_EU"] == 20.0
    assert before.holdings["ETF_EU"].average_cost == 100.0
    assert on_the_day.holdings["ETF_EU"].average_cost == 50.0
    assert [record.net_equity for record in result.records] == [1_000.0] * 4
    at = datetime(2026, 9, 11, 9, 1, tzinfo=PARIS)
    assert on_the_day.splits == (SplitBooked("ETF_EU", EX_DATE, 2.0, 10.0, 20.0, at),)
    assert on_the_day.fractions_paid == ()
    assert on_the_day.fills == ()
    assert [record.splits for record in result.records if record is not on_the_day] == [()] * 3


def test_what_a_reverse_split_leaves_below_a_share_is_paid_at_the_open(
    run: Run, sessions: tuple[date, ...]
) -> None:
    """Ten shares through a 1-for-8 are one share and a quarter, paid at 808 and not 800."""
    result = run(
        {"ETF_EU": after_split(flat(sessions), 0.125)}, split_of(0.125), opens={EX_DATE: 808.0}
    )

    record = result.records[2]
    assert record.splits[0].quantity_after == 1.25
    assert record.quantities["ETF_EU"] == 1.0
    assert record.fractions_paid == (FractionPaid("ETF_EU", 0.25, 808.0, record.splits[0].at),)
    assert record.cash == 202.0
    assert record.net_equity == 1_002.0
    # No order, hence no cost, and the same payment in the gross book.
    assert record.total_cost == 0.0
    assert record.gross_cash == record.cash


def test_a_position_smaller_than_one_new_share_is_paid_in_full(
    run: Run, sessions: tuple[date, ...]
) -> None:
    """Ten shares through a 1-for-20 are half a share: no line is left, and no ghost of one."""
    result = run({"ETF_EU": after_split(flat(sessions), 0.05)}, split_of(0.05), end=EX_DATE)

    record = result.records[-1]
    assert dict(record.holdings) == {}
    assert record.cash == pytest.approx(1_000.0)


def test_a_third_leaves_no_floating_point_share(run: Run, sessions: tuple[date, ...]) -> None:
    """294 shares through a 1-for-3 are 98, though a third is not a float."""
    result = run(
        {"ETF_EU": after_split(flat(sessions), 1.0 / 3.0)}, split_of(1.0 / 3.0), cash=29_400.0
    )

    assert result.records[2].quantities["ETF_EU"] == 98.0
    assert result.records[2].fractions_paid == ()


def test_an_instrument_dealt_in_fractions_has_none_to_pay(
    run: Run, sessions: tuple[date, ...]
) -> None:
    result = run({"ETF_EU": after_split(flat(sessions), 0.125)}, split_of(0.125), step=None)

    assert result.records[2].quantities["ETF_EU"] == 1.25
    assert result.records[2].fractions_paid == ()


# -- against the fund that did not split ------------------------------------------------


@pytest.mark.parametrize("sizing", list(Sizing))
@pytest.mark.parametrize("ratio", [2.0, 0.125])
@pytest.mark.parametrize("ex_date", [date(2026, 9, 10), EX_DATE])
def test_a_rebalanced_book_is_worth_what_it_is_without_the_split(
    run: Run,
    prices: Callable[..., dict[date, float]],
    sizing: Sizing,
    ratio: float,
    ex_date: date,
) -> None:
    """Orders cross the split too: a quantity fixed the evening before is in the old units.

    On 10 September the split falls on the very first purchase, of a fund not
    held yet: without its close restated, the book would invest half - or eight
    times - what was decided.
    """
    funds = {"ETF_EU": prices(100.0, 3.0), "ETF_OTHER": prices(200.0, -5.0)}
    strategy = FixedWeights({"ETF_EU": 0.5, "ETF_OTHER": 0.3})
    twin = run(funds, strategy=strategy, step=None, sizing=sizing, costs=CHARGED)
    split = run(
        funds | {"ETF_EU": after_split(funds["ETF_EU"], ratio, ex_date)},
        split_of(ratio, ex_date=ex_date),
        strategy=strategy,
        step=None,
        sizing=sizing,
        costs=CHARGED,
    )

    for ours, theirs in zip(split.records, twin.records, strict=True):
        assert ours.net_equity == pytest.approx(theirs.net_equity, rel=1e-12)
        assert ours.gross_equity == pytest.approx(theirs.gross_equity, rel=1e-12)
        assert ours.total_cost == pytest.approx(theirs.total_cost, rel=1e-9)
        assert dict(ours.actual_weights) == pytest.approx(dict(theirs.actual_weights))


def test_the_contributions_still_add_up_to_the_result(
    run: Run, prices: Callable[..., dict[date, float]]
) -> None:
    """The fraction paid is part of what the line brought, not an unexplained gain."""
    result = run(
        {"ETF_EU": after_split(prices(100.0, 3.0), 0.125)},
        split_of(0.125),
        costs=CHARGED,
        cash=1_500.0,
    )
    assert result.records[2].fractions_paid

    attribution = InstrumentAttribution.of(result)

    assert attribution.unexplained == pytest.approx(0.0, abs=1e-9)
    assert attribution.get("ETF_EU").pnl == pytest.approx(result.records[-1].net_equity - 1_500.0)


# -- prices that are not there ----------------------------------------------------------


def test_a_fraction_waits_for_the_first_open_that_prints(
    run: Run, sessions: tuple[date, ...]
) -> None:
    """No open on the ex-date: the fraction stays in the book, valued, and is paid the next day."""
    result = run(
        {"ETF_EU": after_split(flat(sessions), 0.125)},
        split_of(0.125),
        contested={EX_DATE: [BarField.OPEN]},
        opens={END: 840.0},
    )

    on_the_day, next_day = result.records[2], result.records[3]
    assert on_the_day.quantities["ETF_EU"] == 1.25
    assert on_the_day.fractions_paid == ()
    assert on_the_day.net_equity == 1_000.0
    assert next_day.quantities["ETF_EU"] == 1.0
    assert next_day.fractions_paid[0].price == 840.0
    assert next_day.cash == 210.0


def test_a_line_waiting_for_its_fraction_is_not_traded(
    run: Run, sessions: tuple[date, ...]
) -> None:
    result = run(
        {"ETF_EU": after_split(flat(sessions), 0.125)},
        split_of(0.125),
        strategy=FixedWeights({"ETF_EU": 0.95}),
        contested={EX_DATE: [BarField.OPEN]},
    )

    record = result.records[2]
    assert record.fills == ()
    assert [reject.reason for reject in record.rejects] == [ExecutionRejectReason.INVALID_QUANTITY]


@pytest.mark.parametrize("missing", [[BarField.CLOSE], [BarField.OPEN, BarField.CLOSE]])
def test_a_last_known_price_is_restated_before_it_values_the_new_shares(
    run: Run, sessions: tuple[date, ...], missing: Sequence[BarField]
) -> None:
    """Twenty shares at yesterday's 100 would be a doubling nobody lived through."""
    result = run(
        {"ETF_EU": after_split(flat(sessions), 2.0)},
        split_of(2.0),
        strategy=FixedWeights({"ETF_EU": 1.0}),
        contested={EX_DATE: missing},
    )

    record = result.records[2]
    assert record.estimated_valuation_instruments == ("ETF_EU",)
    assert record.valuation_prices["ETF_EU"] == 50.0
    assert record.net_equity == 1_000.0


def test_a_stale_close_is_restated_too(run: Run, us_sessions: tuple[date, ...]) -> None:
    """New York is shut on 7 September: the close there is, of the 4th, is in the old units."""
    labor_day = date(2026, 9, 7)
    result = run(
        {"ETF_US": after_split(flat(us_sessions), 2.0, labor_day)},
        [("ETF_US", ActionType.SPLIT, labor_day, 2.0, at_open(labor_day))],
        start=date(2026, 9, 2),
        end=date(2026, 9, 8),
        execution_time=time(16, 1),
    )

    by_day = {record.session_date: record for record in result.records}
    assert by_day[labor_day].estimated_valuation_instruments == ("ETF_US",)
    assert by_day[labor_day].quantities["ETF_US"] == 20.0
    assert [record.net_equity for record in result.records] == [1_000.0] * len(result.records)


# -- what it may not see, and what it still refuses -------------------------------------


def test_a_split_to_come_changes_nothing_before_its_ex_date(
    run: Run, prices: Callable[..., dict[date, float]]
) -> None:
    """The look-ahead guard: until the ex-date, the two runs are the same objects."""
    rising = prices(100.0, 3.0)
    strategy = FixedWeights({"ETF_EU": 0.6})
    twin = run({"ETF_EU": rising}, strategy=strategy, sizing=Sizing.AT_DECISION)
    split = run(
        {"ETF_EU": after_split(rising, 2.0)},
        split_of(2.0),
        strategy=strategy,
        sizing=Sizing.AT_DECISION,
    )

    assert split.records[:2] == twin.records[:2]
    assert split.records[2] != twin.records[2]


def test_a_split_announced_early_is_booked_on_its_ex_date(
    run: Run, sessions: tuple[date, ...]
) -> None:
    """Known ten days before, it still changes no share before the price moves."""
    known = datetime(2026, 9, 1, 6, 0, tzinfo=UTC)
    result = run(
        {"ETF_EU": after_split(flat(sessions), 2.0)},
        [("ETF_EU", ActionType.SPLIT, EX_DATE, 2.0, known)],
    )

    assert [len(record.splits) for record in result.records] == [0, 0, 1, 0]
    assert [record.net_equity for record in result.records] == [1_000.0] * 4


@pytest.mark.parametrize(
    "known",
    [at_open(EX_DATE) + timedelta(hours=1), at_open(END)],
    ids=["after the orders of the ex-date", "on the next session"],
)
def test_a_split_learnt_too_late_stops_the_run(
    run: Run, sessions: tuple[date, ...], known: datetime
) -> None:
    """The book was valued, or traded, in units that were no longer the fund's."""
    with pytest.raises(UnsupportedCorporateAction, match="only known at"):
        run(
            {"ETF_EU": after_split(flat(sessions), 2.0)},
            [("ETF_EU", ActionType.SPLIT, EX_DATE, 2.0, known)],
        )


@pytest.mark.parametrize("kind", [ActionType.DIVIDEND, ActionType.SPIN_OFF])
def test_every_other_action_still_stops_the_run(
    run: Run, sessions: tuple[date, ...], kind: ActionType
) -> None:
    with pytest.raises(UnsupportedCorporateAction, match=f"goes ex on a {kind.value}"):
        run({"ETF_EU": flat(sessions)}, [("ETF_EU", kind, EX_DATE, 1.5, at_open(EX_DATE))])


def test_a_dividend_on_the_day_of_a_split_stops_the_run(
    run: Run, sessions: tuple[date, ...]
) -> None:
    """Decision D2: nothing says whether the amount is per old share or per new one."""
    dividend = ("ETF_EU", ActionType.DIVIDEND, EX_DATE, 1.0, at_open(EX_DATE))

    with pytest.raises(UnsupportedCorporateAction, match="DIVIDEND"):
        run({"ETF_EU": after_split(flat(sessions), 2.0)}, [*split_of(2.0), dividend])


def test_a_dividend_learnt_after_the_orders_stops_the_run(
    run: Run, sessions: tuple[date, ...]
) -> None:
    """It used to pass unseen: not known at the execution, not looked for afterwards."""
    known = at_open(EX_DATE) + timedelta(hours=1)

    with pytest.raises(UnsupportedCorporateAction, match="DIVIDEND"):
        run({"ETF_EU": flat(sessions)}, [("ETF_EU", ActionType.DIVIDEND, EX_DATE, 1.0, known)])
