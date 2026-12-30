"""The event loop: the only place in the project that advances time.

One session at a time, and three instants inside each, in this order::

    execution   the decision of the previous session is filled at this open
    valuation   the book is marked at this session's closes
    decision    the signals run, and the next target is decided on that book

A decision is therefore never filled at a price that produced it. That gap -
decide after the close, trade at the next open - is modelled rather than
assumed away, which is what stops a backtest from buying at the very close it
just read. The instants are declared in the run's
:class:`~quant_backtester.backtest.timetable.BacktestTimetable`, and each
reading of the market is taken at its own: the reader built for the execution
cannot see the close the decision will read, and the one built for the decision
cannot see tomorrow's open.

A decision goes through every layer on its way to the book, and each step is
kept in the record of the session::

    Strategy.decide()         what the strategy wants          TargetAllocation
    PortfolioModel.decide()   what the book may hold of it     ConstrainedTarget
    ExecutionModel            what could be done at the open   orders, fills, rejects
    PortfolioState            what is held afterwards          holdings, cash
    value_state()             what that is worth               valuation, estimates

Nothing above this module sees the reader. The strategy is handed a context
built from the decision instant's reader, and the execution layer is handed the
opening prices of its own instant, each with its status.

Gross and net are reported side by side, as the project requires. They are the
same trades: the gross book pays the market price and no fee, the net book pays
the spread, the slippage and the commission. Re-running the strategy without
costs would let the two books hold different things and stop them being
comparable at all.

A split of a held position is booked before the orders of its ex-date: the
quantity is multiplied by the ratio, the average cost divided by it, and what
is left below a whole lot is paid in cash at the first opening price printed
from then on, at no cost. Every price of before the split the run still needs -
the closes quantities were fixed on, a last known price - is restated in the
new units before it meets the new quantity.

What this version does not model is stated rather than approximated: any other
corporate action on a position the book holds - a dividend, a spin-off - stops
the run. A dividend that never reached the cash would be worse than a run that
refuses to continue.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Protocol, cast

from quant_backtester.backtest.config import BacktestConfig
from quant_backtester.backtest.context import StrategyContext
from quant_backtester.backtest.corporate_actions import FractionPaid, SplitBooked
from quant_backtester.backtest.market import StrategyMarketView
from quant_backtester.backtest.records import BacktestRecord
from quant_backtester.backtest.result import BacktestResult
from quant_backtester.data.calendars import CalendarCoverageError, CalendarRegistry
from quant_backtester.data.instruments import InstrumentRegistry
from quant_backtester.data.reader import MarketDataReader, Observation, PointInTimeReader
from quant_backtester.data.schemas import ActionType, BarField
from quant_backtester.data.universes import StaticUniverse, UniverseSource, universe_definition
from quant_backtester.execution.model import (
    Execution,
    ExecutionModel,
    Sizing,
    opening_price,
)
from quant_backtester.execution.rounding import is_whole_lots, round_down_to_lot
from quant_backtester.portfolio.allocation import PortfolioDecision, PortfolioModel
from quant_backtester.portfolio.constraints import check_trading_universe
from quant_backtester.portfolio.state import PortfolioState, ValuationResult, value_state
from quant_backtester.portfolio.targets import TargetAllocation
from quant_backtester.portfolio.view import PortfolioView
from quant_backtester.provenance import SourceState
from quant_backtester.signals.base import Signal, freeze
from quant_backtester.signals.context import SignalContext
from quant_backtester.signals.engine import SignalEngine, SignalRequest


class Strategy(Protocol):
    """What the engine needs a strategy to be, and nothing more.

    Declared here rather than imported from ``strategies`` because that package
    sits above this one: a layer that needs something from above takes it as an
    argument instead of reaching for it.
    """

    def decide(self, ctx: StrategyContext) -> TargetAllocation:
        """Return what to hold, given one decision instant."""
        ...

    def required_signals(self) -> Sequence[Signal | SignalRequest]:
        """Return the signals this strategy needs computed for each decision."""
        ...

    def definition(self) -> Mapping[str, object]:
        """Return everything that identifies this strategy, serialisable."""
        ...

    def fingerprint(self) -> str:
        """Return a stable hash of the definition."""
        ...


class StrategyMutated(RuntimeError):
    """Raised when a strategy's declared definition changed during its run.

    A strategy is meant to hold no state between decisions: everything
    path-dependent - what is held, what it is worth, how the market moved -
    comes from the context. A strategy that rebuilt its parameters as it went
    would be recorded under a definition that describes its last decision
    rather than all of them, and the experiment could not be reproduced from
    its own result.

    What this guards is the *declared* definition, compared before and after
    the run - and nothing more. A counter in a closure, a module global, a
    file read inside ``decide`` leave the definition as it was and are not
    seen: no fingerprint of Python code proves a function pure (audit A14).
    The contract is the author's to keep, and the way to check it is to run
    the same strategy twice, on a fresh object each time, and compare.
    """


class UnsupportedCorporateAction(RuntimeError):
    """Raised when a held position goes through a corporate action this version does not book.

    A dividend moves value from the price into the cash, and a spin-off into
    another security. Holding on without booking them would show a loss that
    never happened - so the run stops, and says which action on which day,
    rather than report it.

    A split is booked, except when it is learnt too late to be booked before
    the first price in the new units: after the session's orders, or on a
    later session. The book was then valued, and may have traded, in units
    that were no longer the instrument's.
    """


@dataclass(frozen=True, slots=True)
class _Checkpoint:
    """An instant up to which the corporate actions of held positions were looked at."""

    session: date
    at: datetime

    def covers(self, ex_date: date, available_at: datetime) -> bool:
        """Return whether an action was in effect, and known, at this instant."""
        return ex_date <= self.session and available_at <= self.at


@dataclass(frozen=True, slots=True)
class BacktestEngine:
    """Walks the reference calendar: filling at each open, valuing and deciding at each close.

    Attributes
    ----------
    reader : MarketDataReader
        The store, read point in time. The engine is the only holder of it.
        Its reference calendar must be the run's: ages are counted on the
        calendar time advances on.
    calendars : CalendarRegistry
        Venue calendars, for the signals and for the reference timeline.
    strategy : Strategy
        Given a decision context, and nothing else.
    universe : UniverseSource | Sequence[str]
        What the book may hold, asked session by session. A
        :class:`~quant_backtester.data.universes.Universe` carries dated
        memberships, so a run over a changing index chooses among the names
        that were in it on the day - the only way a backtest avoids being a
        study of the survivors. A plain sequence is accepted and wrapped in a
        :class:`~quant_backtester.data.universes.StaticUniverse`: honest for
        two funds that both existed throughout, and a lie for anything with
        entries and exits. An index, a yield or a volatility gauge reaches a
        decision through a
        :class:`~quant_backtester.signals.engine.SignalRequest` of its own,
        which keeps "a thing to read" and "a thing to buy" from being the same
        list.
    config : BacktestConfig
        The period, the cash, the currency, the calendar, the schedule and the
        timetable.
    execution : ExecutionModel
        The fill assumption and the three costs. Required, like the costs
        inside it: no return is reported without a cost model attached.
    portfolio : PortfolioModel
        The limits a decision is held to. None beyond the project's
        invariants by default.
    signals : Sequence[Signal | SignalRequest]
        Signals computed at every decision besides the strategy's own - for a
        run that wants a number recorded that no strategy reads.
    source : SourceState
        The state of the code, as the caller knows it. Recorded as given.

    Raises
    ------
    ValueError
        If the reader counts ages on another calendar than the run advances
        on, the universe is given as a bare id - resolving one is the runner's
        job - or a component is not of the kind expected.
    """

    reader: MarketDataReader
    calendars: CalendarRegistry
    strategy: Strategy
    universe: UniverseSource | Sequence[str]
    config: BacktestConfig
    execution: ExecutionModel
    portfolio: PortfolioModel = field(default_factory=PortfolioModel)
    signals: Sequence[Signal | SignalRequest] = ()
    source: SourceState = field(default_factory=SourceState.unrecorded)

    def __post_init__(self) -> None:
        """Reject a configuration that cannot describe a run, and date the universe."""
        if self.reader.reference_calendar_id != self.config.reference_calendar:
            raise ValueError(
                f"the reader counts ages on {self.reader.reference_calendar_id} and the run "
                f"advances on {self.config.reference_calendar}; a value one session old on "
                "one calendar is fresh on the other"
            )
        if not isinstance(self.execution, ExecutionModel):
            raise ValueError(f"execution must be an ExecutionModel, got {self.execution!r}")
        if not isinstance(self.portfolio, PortfolioModel):
            raise ValueError(f"portfolio must be a PortfolioModel, got {self.portfolio!r}")
        if not isinstance(self.source, SourceState):
            raise ValueError(f"source must be a SourceState, got {self.source!r}")
        if isinstance(self.universe, str):
            raise ValueError(
                f"the universe {self.universe!r} is an id; the engine takes the universe "
                "itself, and the runner is what looks an id up"
            )
        if not isinstance(self.universe, UniverseSource):
            object.__setattr__(self, "universe", StaticUniverse(tuple(self.universe)))
        object.__setattr__(self, "signals", tuple(self.signals))

    @property
    def dated_universe(self) -> UniverseSource:
        """Return the universe in the form the engine asks it: by session."""
        universe = self.universe
        if not isinstance(universe, UniverseSource):
            raise TypeError(f"the universe was not dated: {universe!r}")
        return universe

    @property
    def instruments(self) -> InstrumentRegistry:
        """Return the registry the reader resolves against."""
        return self.reader.instruments

    def run(self) -> BacktestResult:
        """Walk the sessions of the configured period and return what happened.

        Returns
        -------
        BacktestResult
            One record per session, and everything the run was made with.

        Raises
        ------
        ValueError
            If the period holds no session of the reference calendar.
        InvalidTradingUniverse
            If the trading universe holds, on any session of the period, an
            instrument no book could hold - checked before the first session
            is walked, not on the day that instrument first comes up.
        CalendarCoverageError
            If the period reaches outside the reference calendar's coverage.
            Loud on purpose: inventing sessions past the end of a holiday list
            is how a backtest ends up trading on Christmas.
        StrategyMutated
            If the strategy's definition changed while it was deciding.
        UnsupportedCorporateAction
            If a held position goes through a corporate action other than a
            split, or through a split learnt after the first price it affects.

        Notes
        -----
        The target decided on the last session is never filled, since no
        session follows it inside the period. It is still recorded, because
        what a strategy wanted on its last day is part of what the run says.
        """
        config = self.config
        timetable = config.timetable
        calendar = self.calendars.get(config.reference_calendar)
        sessions = [session.session_date for session in calendar.sessions(config.start, config.end)]
        if not sessions:
            raise ValueError(
                f"{config.start} to {config.end} holds no session of {config.reference_calendar}"
            )
        self._check_universe(sessions)
        # Asked once, and used for every decision of this run. A strategy that
        # answered differently on the second session would be computing signals
        # nobody recorded - the declaration and what ran must be one thing.
        declared = self._declared_signals()
        # Taken before the run, not after: a strategy that changed itself while
        # deciding would otherwise be recorded in its final state.
        definition = self._strategy_definition()
        fingerprint = self.strategy.fingerprint()
        configuration = self._configuration(sessions)
        read: set[str] = set()
        # Asked of the calendar only where it can answer: a run ending on the
        # last covered session is a legitimate run, and every-session
        # decisions do not need the session after it (audit R10).
        try:
            following: date | None = calendar.next_session(sessions[-1]).session_date
        except CalendarCoverageError:
            following = None
        deciding = config.schedule.decision_sessions(sessions, following=following)
        signal_engine = SignalEngine()

        state = PortfolioState.opening(
            config.initial_cash, timetable.execution_instant(sessions[0])
        )
        gross_cash = config.initial_cash
        last_known: dict[str, float] = {}
        pending: PortfolioDecision | None = None
        pending_from: date | None = None
        standing = 0.0
        checked: _Checkpoint | None = None
        records: list[BacktestRecord] = []

        for session_date in sessions:
            execution_at = timetable.execution_instant(session_date)
            opening = _Checkpoint(session_date, execution_at)
            state, splits = self._book_splits(state, checked, opening)
            for split in splits:
                if split.instrument_id in last_known:
                    last_known[split.instrument_id] /= split.ratio
            state, fractions = self._pay_fractions(state, opening)
            # The same payment in both books: it carries no cost to take out.
            for paid in fractions:
                gross_cash = gross_cash + paid.cash
                last_known[paid.instrument_id] = paid.price
            execution: Execution | None = None
            if pending is not None:
                execution = self._execute(state, pending, session_date, execution_at, last_known)
                state = execution.state
                for fill in execution.fills:
                    # The same trade, at the price on the screen and with no fee,
                    # booked in the same order as the net book books it.
                    gross_cash = gross_cash + fill.gross_cash_flow
                    last_known[fill.instrument_id] = fill.market_price
            valuation_at = timetable.valuation_instant(session_date)
            closing = _Checkpoint(session_date, valuation_at)
            self._require_nothing_since(state, opening, closing)
            checked = closing
            valuation = self._value(state, closing, last_known)
            last_known.update(valuation.prices)
            decision: PortfolioDecision | None = None
            decision_at: datetime | None = None
            if session_date in deciding:
                decision_at = timetable.decision_instant(session_date)
                decision = self._decide(
                    signal_engine, session_date, decision_at, state, valuation, declared, read
                )
                standing = decision.constrained.invested
            records.append(
                BacktestRecord(
                    session_date=session_date,
                    valuation_time=valuation_at,
                    cash=state.cash,
                    gross_cash=gross_cash,
                    holdings=state.holdings,
                    valuation_prices=valuation.prices,
                    target_invested=standing,
                    estimated_valuation_instruments=valuation.estimated_instruments,
                    execution_time=execution.at if execution is not None else None,
                    executed_decision=pending_from if execution is not None else None,
                    orders=execution.orders if execution is not None else (),
                    fills=execution.fills if execution is not None else (),
                    rejects=execution.rejects if execution is not None else (),
                    decision_time=decision_at,
                    decision=decision,
                    splits=splits,
                    fractions_paid=fractions,
                )
            )
            # Not a decision session: nothing is asked, so nothing is sent at the
            # next open. What stands is the last decision, which the book holds.
            pending = decision
            pending_from = session_date if decision is not None else None

        if self.strategy.fingerprint() != fingerprint:
            raise StrategyMutated(
                "the strategy is not the one it was at the start of the run: its definition "
                "changed while it was deciding. A strategy holds no state between decisions - "
                "what is path-dependent comes from the context."
            )
        # What the strategy read through ctx.market joins the universe and the
        # declared signals, so the report names the history of every series
        # a decision rested on (audit N08, decision D23).
        bases = dict(cast(Mapping[str, object], configuration["history_basis"]))
        for name in sorted(read - set(bases)):
            basis = self.instruments.get(name).history_basis
            bases[name] = None if basis is None else basis.value
        configuration["history_basis"] = dict(sorted(bases.items()))
        return BacktestResult(
            records=tuple(records),
            config=config,
            configuration=configuration,
            strategy_definition=definition,
            strategy_fingerprint=fingerprint,
            source=self.source,
        )

    def _members(self, session_date: date) -> tuple[str, ...]:
        """Return the trading universe on one session, in instrument order.

        Sorted whatever the universe was declared in: two runs over the same
        names written in two orders are the same experiment, and a ranking
        that breaks ties in the order it is asked must not be able to tell
        them apart.
        """
        return tuple(sorted(self.dated_universe.members_at(session_date)))

    def _check_universe(self, sessions: Sequence[date]) -> None:
        """Raise unless every member the universe will ever have in the run could be held.

        Notes
        -----
        Every session is asked, before the first one is walked, and each
        member is checked on the first session it appears on - so the error
        names the day, and a run whose configuration is wrong in its last year
        fails in its first second rather than after seven years of sessions.
        """
        seen: set[str] = set()
        for session_date in sessions:
            new = set(self.dated_universe.members_at(session_date)) - seen
            if new:
                check_trading_universe(
                    new,
                    instruments=self.instruments,
                    base_currency=self.config.base_currency,
                    on=session_date,
                )
                seen |= new

    def _due(
        self, instrument_id: str, since: _Checkpoint, until: _Checkpoint
    ) -> list[tuple[ActionType, date, float]]:
        """Return the actions that took effect, or became known, between two instants.

        Parameters
        ----------
        instrument_id : str
            Instrument to look at.
        since, until : _Checkpoint
            The two instants. An action is in effect at one of them once its
            ex-date is no later than the session and it was knowable at the
            instant: at the open of its ex-date, the first price it affects.

        Returns
        -------
        list[tuple[ActionType, date, float]]
            Type, ex-date and value, in ex-date order.
        """
        actions = self.reader.at(until.at).corporate_actions(instrument_id)
        return [
            (ActionType(kind), ex_date, float(value))
            for kind, ex_date, value, available_at in zip(
                actions["action_type"],
                actions["ex_date"],
                actions["value"],
                actions["available_at_utc"],
                strict=True,
            )
            if until.covers(ex_date, available_at) and not since.covers(ex_date, available_at)
        ]

    def _book_splits(
        self, state: PortfolioState, checked: _Checkpoint | None, opening: _Checkpoint
    ) -> tuple[PortfolioState, tuple[SplitBooked, ...]]:
        """Apply the splits of held positions, before anything is traded in the new units.

        Parameters
        ----------
        state : PortfolioState
            The book before this session's fills.
        checked : _Checkpoint | None
            The previous session's valuation; ``None`` on the first session,
            when nothing is held yet.
        opening : _Checkpoint
            The execution instant of the session about to be walked.

        Returns
        -------
        tuple[PortfolioState, tuple[SplitBooked, ...]]
            The book in the new units, and what was booked, in instrument
            order then ex-date order.

        Raises
        ------
        UnsupportedCorporateAction
            On any other action, whatever the strategy was about to do at
            this open - a sale would take place after the event - and on a
            split whose ex-date is no later than the previous session.
        """
        if checked is None:
            return state, ()
        booked: list[SplitBooked] = []
        for instrument_id in state.holdings:
            for kind, ex_date, value in self._due(instrument_id, checked, opening):
                if kind is not ActionType.SPLIT:
                    raise _unsupported(instrument_id, kind, ex_date, value)
                if ex_date <= checked.session:
                    raise _learnt_late(instrument_id, kind, ex_date, value, opening.at)
                before = state.quantity(instrument_id)
                state = state.split(instrument_id, value, opening.at)
                booked.append(
                    SplitBooked(
                        instrument_id=instrument_id,
                        ex_date=ex_date,
                        ratio=value,
                        quantity_before=before,
                        quantity_after=state.quantity(instrument_id),
                        at=opening.at,
                    )
                )
        return state, tuple(booked)

    def _require_nothing_since(
        self, state: PortfolioState, opening: _Checkpoint, closing: _Checkpoint
    ) -> None:
        """Raise if a held position went through an action between the open and the valuation.

        Notes
        -----
        It happens to an instrument whose venue opens after the run's
        execution instant: its ex-date is this session, and nothing said so
        when the orders were sent. The close about to value the book is in the
        new units and the quantity is not.
        """
        for instrument_id in state.holdings:
            for kind, ex_date, value in self._due(instrument_id, opening, closing):
                if kind is not ActionType.SPLIT:
                    raise _unsupported(instrument_id, kind, ex_date, value)
                raise _learnt_late(instrument_id, kind, ex_date, value, closing.at)

    def _pay_fractions(
        self, state: PortfolioState, opening: _Checkpoint
    ) -> tuple[PortfolioState, tuple[FractionPaid, ...]]:
        """Pay in cash what a split left below a whole lot, at this session's open.

        Notes
        -----
        Only a split can leave such a position: orders are whole lots. Without
        an opening price of this very session the fraction stays in the book,
        valued with the rest, and is paid at the first open that prints; until
        then the line cannot be traded, for want of the same price. An
        instrument dealt in fractions has none to pay.
        """
        steps = {name: self.instruments.get(name).quantity_step for name in state.holdings}
        broken = [
            name
            for name, holding in state.holdings.items()
            if not is_whole_lots(holding.quantity, steps[name])
        ]
        if not broken:
            return state, ()
        quotes = self.reader.at(opening.at).observations(
            broken, self.config.timetable.execution.field
        )
        paid: list[FractionPaid] = []
        for name in broken:
            price = opening_price(quotes[name], opening.at, opening.session)
            if price is None:
                continue
            held = state.quantity(name)
            kept = round_down_to_lot(held, steps[name])
            payment = FractionPaid(name, held - kept, price, opening.at)
            state = state.fraction_paid(name, kept, payment.cash, opening.at)
            paid.append(payment)
        return state, tuple(paid)

    @staticmethod
    def _in_units_of(
        market: PointInTimeReader, session_date: date, observation: Observation
    ) -> float | None:
        """Return an observed price in the units the instrument trades in on a session.

        Parameters
        ----------
        market : PointInTimeReader
            The reader of the instant the price is used at: only a split known
            then is counted.
        session_date : date
            The session the price is used on.
        observation : Observation
            The price, and the session it describes.

        Returns
        -------
        float | None
            The price divided by the ratio of every split between the two
            sessions; ``None`` when there is no price.
        """
        price, seen_on = observation.value, observation.observation_date
        if price is None or seen_on is None or seen_on >= session_date:
            return price
        actions = market.corporate_actions(observation.instrument_id)
        for kind, ex_date, value in zip(
            actions["action_type"], actions["ex_date"], actions["value"], strict=True
        ):
            if ActionType(kind) is ActionType.SPLIT and seen_on < ex_date <= session_date:
                price = price / float(value)
        return price

    def _execute(
        self,
        state: PortfolioState,
        decision: PortfolioDecision,
        session_date: date,
        at: datetime,
        last_known: Mapping[str, float],
    ) -> Execution:
        """Fill the previous decision at this session's opening auction.

        Notes
        -----
        The prices are read at the execution instant and nowhere else, with
        their status: only an opening price of this session is ever traded
        on. The universe passed on is this session's, so a name that left it
        between the decision and the open is not bought - and may always be
        sold. A decision to keep the positions is carried out too, as an
        execution with nothing to do: the record says the decision was acted
        on, and that acting on it sent no order.

        Quantities fixed at the decision are fixed in the units of that
        evening. If the instrument - held or not - splits before this open,
        its close is divided by the ratio, as a pending order is restated: the
        amount to invest is the one that was decided.
        """
        market = self.reader.at(at)
        wanted = sorted(set(decision.accepted_weights) | set(state.holdings))
        quotes = market.observations(wanted, self.config.timetable.execution.field)
        decision_closes: dict[str, float] | None = None
        if self.execution.sizing is Sizing.AT_DECISION:
            # Read at the decision instant, never later: the quantities an
            # account fixes overnight are fixed on what it knew overnight.
            observed = self.reader.at(decision.as_of).observations(wanted, BarField.CLOSE)
            decision_closes = {
                name: close
                for name, observation in observed.items()
                if (close := self._in_units_of(market, session_date, observation)) is not None
            }
        return self.execution.rebalance(
            state,
            decision.accepted_weights,
            at=at,
            session=session_date,
            quotes=quotes,
            last_known=last_known,
            instruments=self.instruments,
            base_currency=self.config.base_currency,
            universe=self._members(session_date),
            hold=decision.holds_positions,
            keep=decision.kept,
            cash_shares=decision.cash_shares,
            decision_closes=decision_closes,
        )

    def _value(
        self, state: PortfolioState, closing: _Checkpoint, last_known: Mapping[str, float]
    ) -> ValuationResult:
        """Mark the book at the closing prices knowable at the valuation instant.

        A stale close from before a split is restated in the units now held.
        """
        held = sorted(state.holdings)
        if not held:
            return value_state(state, {}, last_known, closing.at)
        market = self.reader.at(closing.at)
        observations = {
            name: replace(
                observation, value=self._in_units_of(market, closing.session, observation)
            )
            for name, observation in market.observations(held, BarField.CLOSE).items()
        }
        return value_state(state, observations, last_known, closing.at)

    def _decide(
        self,
        engine: SignalEngine,
        session_date: date,
        at: datetime,
        state: PortfolioState,
        valuation: ValuationResult,
        declared: Sequence[Signal | SignalRequest],
        read: set[str],
    ) -> PortfolioDecision:
        """Compute the signals, ask the strategy, and hold its answer to the portfolio's rules.

        Parameters
        ----------
        engine : SignalEngine
            Computes the declared signals for this decision.
        session_date : date
            The session being decided on.
        at : datetime
            The decision instant.
        state : PortfolioState
            The book, before the order this decision will produce.
        valuation : ValuationResult
            What it was just valued at.
        declared : Sequence[Signal | SignalRequest]
            The signals of the run, resolved once at its start.
        read : set[str]
            Every instrument the strategy has asked the market view about so
            far in the run; added to.

        Returns
        -------
        PortfolioDecision
            What the strategy asked for and what the book may hold of it.

        Raises
        ------
        TypeError
            If the strategy answers with something other than an allocation.
        ValueError
            If the allocation answers for another instant than the decision.
        InadmissibleTarget
            If it names an instrument the book may not hold.

        Notes
        -----
        Every universe is asked about this session, the trading one and each
        signal's own, and every list of names is put in instrument order
        before anything is computed on it. A request carrying a dated universe
        is resolved here because here is the only place that knows which
        session is being decided.
        """
        members = self._members(session_date)
        context = SignalContext(
            market=self.reader.at(at), instruments=self.instruments, calendars=self.calendars
        )
        requests = [_canonical(item, session_date) for item in declared]
        snapshot = engine.compute(context, requests, list(members))
        ctx = StrategyContext(
            as_of=context.as_of,
            signals=snapshot,
            market=StrategyMarketView(context, read),
            portfolio=PortfolioView.of(state, valuation.prices, context.as_of),
            universe=members,
            instruments=self.instruments,
        )
        requested = self.strategy.decide(ctx)
        if not isinstance(requested, TargetAllocation):
            raise TypeError(
                f"the strategy returned {requested!r}; a decision is a TargetAllocation"
            )
        if requested.as_of != context.as_of:
            raise ValueError(
                f"the strategy answered for {requested.as_of} and was asked at {context.as_of}"
            )
        if requested.hold_positions and dict(requested.weights) != dict(ctx.portfolio.weights):
            raise ValueError(
                "a decision to keep the positions must record the book as it is: it asked "
                f"for {dict(requested.weights)} and the book was {dict(ctx.portfolio.weights)}"
            )
        book = dict(ctx.portfolio.weights)
        misrecorded = sorted(
            name for name in requested.kept if requested.weights[name] != book.get(name)
        )
        if misrecorded:
            raise ValueError(
                f"{', '.join(misrecorded)} is kept at a weight that is not the book's: a kept "
                "line is recorded as it is"
            )
        return self.portfolio.decide(
            requested,
            instruments=self.instruments,
            universe=members,
            base_currency=self.config.base_currency,
        )

    def _declared_signals(self) -> tuple[Signal | SignalRequest, ...]:
        """Return the signals to compute: the engine's, plus the strategy's own.

        Notes
        -----
        A strategy declares what it reads, so that nobody can run one while
        forgetting a signal it needs - a mistake that produces a ``KeyError``
        deep inside a decision at best, and a different backtest at worst.
        """
        return (*self.signals, *self.strategy.required_signals())

    def _strategy_definition(self) -> Mapping[str, object]:
        """Return the strategy's definition, frozen, or refuse a strategy that has none."""
        definition = self.strategy.definition()
        if not isinstance(definition, Mapping):
            raise TypeError(
                f"the strategy's definition is {definition!r}; a run records what it ran, and "
                "a strategy that cannot say what it is cannot be recorded"
            )
        frozen = freeze(dict(definition))
        assert isinstance(frozen, Mapping)
        return frozen

    def _configuration(self, sessions: Sequence[date]) -> dict[str, object]:
        """Return everything the numbers of a run depend on, apart from the strategy.

        Notes
        -----
        The lot size of every instrument the book could hold during the run is
        recorded beside the rest: it is read from the registry, and a registry
        edited afterwards would otherwise change what a result says it was run
        with.
        """
        members = sorted(
            {name for session in sessions for name in self.dated_universe.members_at(session)}
        )
        return {
            **self.config.definition(),
            "universe": universe_definition(self.dated_universe),
            "signals": [_signal_definition(item) for item in self.signals],
            "portfolio": self.portfolio.definition(),
            "execution": self.execution.definition(),
            "quantity_steps": {name: self.instruments.get(name).quantity_step for name in members},
            # Decision D9: a decision is sent to the next open and to that one
            # only. An order refused there is not carried: the next decision
            # replaces it, and on a monthly schedule that is a month away.
            "decision_lifetime": "one execution",
            # What each instrument the run reads is, as a record of the past:
            # a RESTATED series read by a signal is look-ahead the report has
            # to name (audit, section 7.3).
            "history_basis": {
                name: (basis.value if (basis := self.instruments.get(name).history_basis) else None)
                for name in sorted(set(members) | self._requested_names(sessions))
            },
        }

    def _requested_names(self, sessions: Sequence[date]) -> set[str]:
        """Return every instrument a declared signal names on any session of the run.

        Includes what a signal reads beside the instruments it is asked about
        (:meth:`~quant_backtester.signals.base.Signal.referenced_instruments`):
        a market it fits on, an FX series it converts with.
        """
        names: set[str] = set()
        for item in self._declared_signals():
            signal = item.signal if isinstance(item, SignalRequest) else item
            names.update(signal.referenced_instruments())
            if not isinstance(item, SignalRequest):
                continue
            for session in sessions:
                resolved = item.resolved(session).names()
                if resolved is None:
                    break
                names.update(resolved)
        return names


def _unsupported(
    instrument_id: str, kind: ActionType, ex_date: date, value: float
) -> UnsupportedCorporateAction:
    """Return the error for an action this version does not book."""
    return UnsupportedCorporateAction(
        f"{instrument_id} is held and goes ex on a {kind.value} of {value} on {ex_date}. This "
        "version books a split and no other corporate action - a dividend would never reach "
        "the cash and what a spin-off distributes is unknown - so the run stops rather than "
        "report a loss that did not happen."
    )


def _learnt_late(
    instrument_id: str, kind: ActionType, ex_date: date, value: float, at: datetime
) -> UnsupportedCorporateAction:
    """Return the error for a split learnt after the first price it affects."""
    return UnsupportedCorporateAction(
        f"{instrument_id} is held and its {kind.value} of {value} on {ex_date} is only known "
        f"at {at.isoformat()}, after an execution or a valuation in the new units. A split is "
        "booked before the orders of its ex-date or not at all, so the run stops."
    )


def _canonical(item: Signal | SignalRequest, session_date: date) -> Signal | SignalRequest:
    """Return a declared signal resolved for one session, its names in instrument order."""
    if not isinstance(item, SignalRequest):
        return item
    resolved = item.resolved(session_date)
    names = resolved.names()
    if names is None:
        return resolved
    return replace(resolved, instruments=tuple(sorted(names)))


def _signal_definition(item: Signal | SignalRequest) -> Mapping[str, object]:
    """Return one engine-level signal's definition, its own universe included."""
    if isinstance(item, SignalRequest):
        return item.definition()
    return {"signal": item.definition_json(), "instruments": None}
