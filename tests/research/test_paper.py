"""A paper plan is committed to before it starts, and its log keeps what was done."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from quant_backtester.backtest.runner import StrategyRunner
from quant_backtester.backtest.schedule import EverySession
from quant_backtester.backtest.timetable import BacktestTimetable
from quant_backtester.data.calendars import TradingCalendar
from quant_backtester.data.repository import MarketDataRepository
from quant_backtester.data.schemas import ActionType
from quant_backtester.execution.costs import CostModel
from quant_backtester.execution.model import ExecutionModel
from quant_backtester.provenance import SourceState, SourceStatus
from quant_backtester.research.paper import (
    PaperEntry,
    PaperLog,
    PaperPlan,
    PaperPlanBroken,
    contract_id,
    entries_of,
    last_complete_session,
    last_ready_session,
    run_plan,
    series_short_of,
    session_held_back,
)
from quant_backtester.research.references import BuyAndHold

STRATEGY = BuyAndHold(instruments=("ETF_EU",))
AT = datetime(2026, 9, 26, 22, 0, tzinfo=UTC)
COMMIT = "0123456789abcdef0123456789abcdef01234567"
PARIS = ZoneInfo("Europe/Paris")
COMMITTED_LOGS = Path(__file__).resolve().parents[2] / "research" / "paper"


@pytest.fixture
def plan_runner(research_runner: StrategyRunner) -> StrategyRunner:
    """Return the runner a plan is run with."""
    return research_runner


@pytest.fixture
def plan(plan_runner: StrategyRunner) -> PaperPlan:
    """Return a plan committed to the plan runner's own contract."""
    probe = plan_runner.run(STRATEGY, ["ETF_EU"], "2026-09-14", "2026-09-14")
    return PaperPlan(
        name="hold_eu",
        start=date(2026, 9, 9),
        universe=("ETF_EU",),
        contract_id=contract_id(probe),
        note="buy and hold, measured forward",
    )


def log_of(plan: PaperPlan, tmp_path: Path) -> PaperLog:
    return PaperLog(tmp_path / f"{plan.name}.jsonl", plan)


def test_a_plan_runs_from_its_start_and_logs_every_session(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None
    log = log_of(plan, tmp_path)

    appended = log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT)

    assert [entry.session_date for entry in appended] == [
        "2026-09-09",
        "2026-09-10",
        "2026-09-11",
        "2026-09-14",
    ]
    assert log.entries() == appended
    bought = appended[1]
    assert bought.fills[0]["instrument_id"] == "ETF_EU"
    assert bought.holdings["ETF_EU"] == pytest.approx(bought.fills[0]["quantity"])


def test_a_plan_checks_its_contract_before_it_starts(
    plan: PaperPlan, plan_runner: StrategyRunner
) -> None:
    """Misconfigured before its start, it fails before its start."""
    early = replace(plan, start=date(2026, 10, 1))
    assert run_plan(early, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14)) is None

    charged = replace(plan_runner, execution=ExecutionModel(CostModel(commission_rate=0.01)))
    with pytest.raises(PaperPlanBroken, match="new plan"):
        run_plan(early, charged, STRATEGY, EverySession(), date(2026, 9, 14))


@pytest.mark.parametrize(
    "change",
    ["costs", "cash", "schedule", "strategy"],
)
def test_the_same_fingerprint_is_not_the_same_experiment(
    plan: PaperPlan, plan_runner: StrategyRunner, change: str
) -> None:
    """Audit N03: costs going from 0 to 1% under one fingerprint used to be accepted."""
    runner, strategy = plan_runner, STRATEGY
    if change == "costs":
        runner = replace(runner, execution=ExecutionModel(CostModel(commission_rate=0.01)))
    elif change == "cash":
        runner = replace(runner, initial_cash=20_000.0)
    elif change == "schedule":
        from quant_backtester.backtest.schedule import Weekly

        with pytest.raises(PaperPlanBroken, match="new plan"):
            run_plan(plan, runner, strategy, Weekly(), date(2026, 9, 14))
        return
    else:
        strategy = BuyAndHold(instruments=("ETF_EU",), strategy_id="another")

    with pytest.raises(PaperPlanBroken, match="new plan"):
        run_plan(plan, runner, strategy, EverySession(), date(2026, 9, 14))


@pytest.mark.parametrize(
    "state",
    [SourceState(SourceStatus.DIRTY, COMMIT), SourceState.unrecorded()],
    ids=["dirty", "unrecorded"],
)
def test_only_committed_code_advances_a_plan(
    plan: PaperPlan, plan_runner: StrategyRunner, state: SourceState
) -> None:
    with pytest.raises(PaperPlanBroken, match="committed code"):
        run_plan(
            plan, replace(plan_runner, source=state), STRATEGY, EverySession(), date(2026, 9, 14)
        )


def test_a_rewritten_position_is_caught_behind_an_unchanged_equity(
    plan: PaperPlan,
    plan_runner: StrategyRunner,
    repository: MarketDataRepository,
    make_bars: Callable[..., pd.DataFrame],
    xpar: TradingCalendar,
    tmp_path: Path,
) -> None:
    """Audit N02: 100 shares at 100 became 200 at 50, and every logged equity stayed 10 000."""
    days = [date(2026, 9, 9), date(2026, 9, 10), date(2026, 9, 11), date(2026, 9, 14)]
    repository.save_checked_bars("ETF_EU", make_bars("ETF_EU", xpar, dict.fromkeys(days, 100.0)))
    log = log_of(plan, tmp_path)
    first = run_plan(plan, plan_runner, STRATEGY, EverySession(), days[2])
    assert first is not None
    log.extend(entries_of(first), git_commit=COMMIT, logged_at=AT)
    assert [entry.net_equity for entry in log.entries()] == pytest.approx([10_000.0] * 3)

    revised = dict.fromkeys(days[:3], 50.0) | {days[3]: 100.0}
    repository.save_checked_bars("ETF_EU", make_bars("ETF_EU", xpar, revised))
    later = run_plan(plan, plan_runner, STRATEGY, EverySession(), days[3])
    assert later is not None
    assert [entry.net_equity for entry in entries_of(later)[:3]] == pytest.approx([10_000.0] * 3)

    with pytest.raises(PaperPlanBroken, match="has changed"):
        log.extend(entries_of(later), git_commit=COMMIT, logged_at=AT)
    assert len(log.entries()) == 3


def test_a_log_grows_and_a_second_run_changes_nothing(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    log = log_of(plan, tmp_path)
    first = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 10))
    later = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert first is not None and later is not None

    log.extend(entries_of(first), git_commit=COMMIT, logged_at=AT)
    appended = log.extend(entries_of(later), git_commit=COMMIT, logged_at=AT)
    again = log.extend(entries_of(later), git_commit=COMMIT, logged_at=AT)

    assert [entry.session_date for entry in appended] == ["2026-09-11", "2026-09-14"]
    assert again == []
    assert len(log.entries()) == 4


def test_two_writers_at_once_log_each_session_once(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    """Audit N07: both read before either wrote, and a session was logged twice."""
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None
    entries = entries_of(result)
    start = threading.Barrier(4)

    def write() -> None:
        start.wait()
        PaperLog(tmp_path / "hold_eu.jsonl", plan).extend(entries, git_commit=COMMIT, logged_at=AT)

    writers = [threading.Thread(target=write) for _ in range(4)]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join()

    dates = [entry.session_date for entry in log_of(plan, tmp_path).entries()]
    assert dates == sorted(set(dates))
    assert len(dates) == 4


def test_a_log_started_under_another_contract_is_refused(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None
    log_of(plan, tmp_path).extend(entries_of(result), git_commit=COMMIT, logged_at=AT)

    other = replace(plan, contract_id="f" * 64)

    with pytest.raises(PaperPlanBroken, match="was started under"):
        log_of(other, tmp_path).entries()


def test_a_session_is_ready_once_its_decision_instant_has_passed(
    plan: PaperPlan, plan_runner: StrategyRunner
) -> None:
    """C06: decided at 23:00 Paris, so not at 22:59, and yes at 23:01."""
    monday = date(2026, 9, 14)
    before = datetime(2026, 9, 14, 22, 59, tzinfo=PARIS)
    after = datetime(2026, 9, 14, 23, 1, tzinfo=PARIS)

    assert last_ready_session(plan_runner, plan, monday, before) == date(2026, 9, 11)
    assert last_ready_session(plan_runner, plan, monday, after) == monday


def test_a_session_without_a_close_of_its_own_is_not_ready(
    plan: PaperPlan,
    plan_runner: StrategyRunner,
    repository: MarketDataRepository,
    make_bars: Callable[..., pd.DataFrame],
    xpar: TradingCalendar,
) -> None:
    """The store has Friday and nothing of Monday yet: Monday is not logged."""
    days = [date(2026, 9, 9), date(2026, 9, 10), date(2026, 9, 11)]
    repository.save_checked_bars("ETF_EU", make_bars("ETF_EU", xpar, dict.fromkeys(days, 100.0)))
    late = datetime(2026, 9, 15, 12, 0, tzinfo=PARIS)

    assert last_ready_session(plan_runner, plan, date(2026, 9, 14), late) == date(2026, 9, 11)


def test_a_plan_says_what_it_tests(plan: PaperPlan) -> None:
    with pytest.raises(ValueError, match="does not say"):
        replace(plan, note=" ")


def test_a_plan_names_each_instrument_once(plan: PaperPlan) -> None:
    with pytest.raises(ValueError, match="no instrument, or one twice"):
        replace(plan, universe=())
    with pytest.raises(ValueError, match="no instrument, or one twice"):
        replace(plan, universe=("ETF_EU", "ETF_EU"))


def test_a_plan_is_read_from_its_committed_file(plan: PaperPlan, tmp_path: Path) -> None:
    path = tmp_path / "hold_eu.toml"
    path.write_text(
        f'name = "{plan.name}"\nstart = {plan.start}\nuniverse = ["ETF_EU"]\n'
        f'contract_id = "{plan.contract_id}"\nnote = "{plan.note}"\n'
    )
    assert PaperPlan.from_toml(path) == plan
    path.write_text(path.read_text() + "extra = 1\n")
    with pytest.raises(ValueError, match="exactly the keys"):
        PaperPlan.from_toml(path)


def test_a_universe_member_without_a_close_holds_the_session_back(
    plan: PaperPlan, plan_runner: StrategyRunner
) -> None:
    """Every instrument of the plan, not only the one held, has to have closed."""
    monday = date(2026, 9, 14)
    after = datetime(2026, 9, 14, 23, 1, tzinfo=PARIS)
    both = replace(plan, universe=("ETF_EU", "ETF_OTHER"))
    assert last_ready_session(plan_runner, both, monday, after) == monday
    # Capped by the caller: nothing later than what it knows to be complete.
    assert last_ready_session(plan_runner, both, date(2026, 9, 11), after) == date(2026, 9, 11)


def complete_at(
    xpar: TradingCalendar,
    stored: Mapping[str, date | None],
    now: datetime,
    not_before: date = date(2026, 9, 1),
) -> date | None:
    """Two series: a Paris fund, whole at its close, and a rate published the next morning."""
    timetable = BacktestTimetable(
        decision_time=time(23, 0), execution_time=time(9, 1), valuation_time=time(23, 0)
    )

    def published_until(name: str, at: datetime) -> date:
        day = at.astimezone(PARIS).date()
        if name == "RATE":
            day -= timedelta(days=1)
        session = xpar.session(day) or xpar.previous_session(day)
        assert session is not None
        return session.session_date

    return last_complete_session(
        xpar, timetable, list(stored), published_until, stored.__getitem__, now, not_before
    )


def test_a_session_is_complete_once_everything_published_at_its_decision_is_stored(
    xpar: TradingCalendar,
) -> None:
    friday, monday = date(2026, 9, 11), date(2026, 9, 14)
    late = datetime(2026, 9, 15, 8, 0, tzinfo=PARIS)
    # Monday's decision reads Monday's close and Friday's rate.
    assert complete_at(xpar, {"FUND": monday, "RATE": friday}, late) == monday
    # A store ahead of the decision is complete for it just the same.
    assert complete_at(xpar, {"FUND": monday, "RATE": monday}, late) == monday


def test_a_series_that_lags_holds_every_plan_back(xpar: TradingCalendar) -> None:
    thursday, friday, monday = date(2026, 9, 10), date(2026, 9, 11), date(2026, 9, 14)
    late = datetime(2026, 9, 15, 8, 0, tzinfo=PARIS)
    # The rate stopped on Thursday: Monday's decision would read a Friday value not stored.
    assert complete_at(xpar, {"FUND": monday, "RATE": thursday}, late) == friday
    # The fund stopped on Friday.
    assert complete_at(xpar, {"FUND": friday, "RATE": friday}, late) == friday


def bound_on_a_day_without_an_observation(
    xpar: TradingCalendar, stored: Mapping[str, date | None], now: datetime
) -> tuple[date | None, tuple[date, dict[str, tuple[date | None, date]]] | None]:
    """Return what is complete and held back with a rate whose Monday bound is the Sunday."""
    timetable = BacktestTimetable(
        decision_time=time(23, 0), execution_time=time(9, 1), valuation_time=time(23, 0)
    )

    def published_until(name: str, at: datetime) -> date:
        day = at.astimezone(PARIS).date()
        return day if name == "FUND" else day - timedelta(days=1)

    arguments = (
        xpar, timetable, list(stored), published_until, stored.__getitem__, now, date(2026, 9, 1)
    )  # fmt: skip
    return last_complete_session(*arguments), session_held_back(*arguments)


def test_a_bound_without_an_observation_waits_for_the_next_one(xpar: TradingCalendar) -> None:
    """Friday's rate is all there is on Monday evening, and the store cannot show it."""
    friday, sunday, monday = date(2026, 9, 11), date(2026, 9, 13), date(2026, 9, 14)
    tuesday_morning = datetime(2026, 9, 15, 8, 0, tzinfo=PARIS)
    complete, held_back = bound_on_a_day_without_an_observation(
        xpar, {"FUND": monday, "RATE": friday}, tuesday_morning
    )
    # Not logged on a guess: a rate served late looks the same from here.
    assert complete == friday
    assert held_back == (monday, {"RATE": (friday, sunday)})
    # Monday's rate arrives: it is past the bound, and the session is complete.
    complete, held_back = bound_on_a_day_without_an_observation(
        xpar, {"FUND": monday, "RATE": monday}, tuesday_morning
    )
    assert (complete, held_back) == (monday, None)


def test_the_series_short_of_a_decision_are_named_with_what_they_have_to_reach() -> None:
    at = datetime(2026, 9, 14, 23, 0, tzinfo=PARIS)
    stored: dict[str, date | None] = {
        "WHOLE": date(2026, 9, 14),
        "AHEAD": date(2026, 9, 15),
        "SHORT": date(2026, 9, 11),
        "EMPTY": None,
    }
    short = series_short_of(
        list(stored), lambda _name, instant: instant.date(), stored.__getitem__, at
    )
    assert short == {
        "SHORT": (date(2026, 9, 11), date(2026, 9, 14)),
        "EMPTY": (None, date(2026, 9, 14)),
    }
    assert series_short_of([], lambda _name, instant: instant.date(), stored.__getitem__, at) == {}


def test_nothing_is_held_back_before_any_decision_or_with_a_naive_clock(
    xpar: TradingCalendar,
) -> None:
    stored: dict[str, date | None] = {"FUND": None, "RATE": None}
    timetable = BacktestTimetable(
        decision_time=time(23, 0), execution_time=time(9, 1), valuation_time=time(23, 0)
    )

    def held_back(now: datetime) -> object:
        return session_held_back(
            xpar, timetable, list(stored), lambda _n, at: at.date(), stored.__getitem__, now,
            date(2026, 9, 14),
        )  # fmt: skip

    # Monday 14 September is the first session of interest and has not been decided.
    assert held_back(datetime(2026, 9, 14, 22, 0, tzinfo=PARIS)) is None
    assert held_back(datetime(2026, 9, 14, 23, 0, tzinfo=PARIS)) is not None
    with pytest.raises(ValueError, match="timezone-aware"):
        held_back(datetime(2026, 9, 14, 23, 0))


def test_a_session_is_not_complete_before_its_decision_instant(xpar: TradingCalendar) -> None:
    friday, monday = date(2026, 9, 11), date(2026, 9, 14)
    stored = {"FUND": monday, "RATE": friday}
    assert complete_at(xpar, stored, datetime(2026, 9, 14, 22, 59, tzinfo=PARIS)) == friday
    assert complete_at(xpar, stored, datetime(2026, 9, 14, 23, 0, tzinfo=PARIS)) == monday


def test_an_empty_series_or_a_store_too_far_behind_completes_nothing(
    xpar: TradingCalendar,
) -> None:
    monday = date(2026, 9, 14)
    late = datetime(2026, 9, 15, 8, 0, tzinfo=PARIS)
    assert complete_at(xpar, {"FUND": monday, "RATE": None}, late) is None
    stale = {"FUND": date(2026, 9, 4), "RATE": date(2026, 9, 4)}
    assert complete_at(xpar, stale, late, not_before=date(2026, 9, 9)) is None
    assert complete_at(xpar, stale, late, not_before=date(2026, 9, 1)) == date(2026, 9, 4)
    with pytest.raises(ValueError, match="timezone-aware"):
        complete_at(xpar, stale, datetime(2026, 9, 15, 8, 0))


def test_an_empty_log_file_is_a_log_with_no_session(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    """A file touched, or left by a first run that wrote nothing, is started like a new one."""
    log = log_of(plan, tmp_path)
    log.path.write_bytes(b"")
    assert log.entries() == []
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None

    appended = log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT)

    assert len(appended) == 4 and log.entries() == appended
    assert log.path.read_text().splitlines()[0].startswith('{"contract_id"')


@pytest.mark.parametrize("cut", [1, 40], ids=["line-break-lost", "line-half-written"])
def test_a_line_an_interrupted_append_left_is_logged_again_whole(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path, cut: int
) -> None:
    """The host froze mid-append: what follows the last line break was never a logged session."""
    log = log_of(plan, tmp_path)
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None
    entries = entries_of(result)
    log.extend(entries, git_commit=COMMIT, logged_at=AT)
    whole = log.path.read_bytes()
    log.path.write_bytes(whole[:-cut])

    assert [entry.session_date for entry in log.entries()] == [
        "2026-09-09",
        "2026-09-10",
        "2026-09-11",
    ]
    appended = log.extend(entries, git_commit=COMMIT, logged_at=AT)

    assert [entry.session_date for entry in appended] == ["2026-09-14"]
    assert log.path.read_bytes() == whole


def test_a_header_half_written_is_written_again(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    log = log_of(plan, tmp_path)
    log.path.write_text('{"contract_id": "abc')
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 10))
    assert result is not None

    log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT)

    assert len(log.entries()) == 2
    assert len(log.path.read_text().splitlines()) == 3


def test_a_complete_line_that_is_not_a_log_line_stops_the_run(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    """Damage inside the log is not an interrupted append: nothing is repaired or appended."""
    log = log_of(plan, tmp_path)
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None
    log.extend(entries_of(result)[:2], git_commit=COMMIT, logged_at=AT)
    for damage in ("not json\n", '{"entry": {"session_date": "2026-09-11"}}\n', "[1]\n"):
        before = log.path.read_text()
        log.path.write_text(before + damage)
        with pytest.raises(PaperPlanBroken, match="edited or damaged"):
            log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT)
        assert log.path.read_text() == before + damage
        log.path.write_text(before)


@pytest.mark.parametrize("blank", ["\n", "\n\n\n"])
def test_a_log_of_blank_lines_gets_its_header_before_its_first_session(
    blank: str, plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    """Saved empty by an editor: a line break and no line. The header is not skipped."""
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None
    log = log_of(plan, tmp_path)
    log.path.write_text(blank)

    assert log.entries() == []
    appended = log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT)

    assert len(appended) == 4
    assert json.loads(log.path.read_text().splitlines()[0])["contract_id"] == plan.contract_id
    assert log.entries() == appended


def test_a_complete_line_of_bytes_that_are_not_text_stops_the_run(
    plan: PaperPlan, plan_runner: StrategyRunner, tmp_path: Path
) -> None:
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), date(2026, 9, 14))
    assert result is not None
    log = log_of(plan, tmp_path)
    log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT)
    with log.path.open("ab") as stream:
        stream.write(b"\xff\xfe not utf-8\n")
    with pytest.raises(PaperPlanBroken, match="edited or damaged"):
        log.entries()


def test_a_split_is_logged_and_no_other_line_mentions_it(
    plan: PaperPlan,
    plan_runner: StrategyRunner,
    repository: MarketDataRepository,
    make_bars: Callable[..., pd.DataFrame],
    make_actions: Callable[..., pd.DataFrame],
    xpar: TradingCalendar,
    tmp_path: Path,
) -> None:
    """The holdings double without a fill, so the line says why, and only that line."""
    days = [date(2026, 9, 9), date(2026, 9, 10), date(2026, 9, 11), date(2026, 9, 14)]
    prices = {day: 50.0 if day >= days[2] else 100.0 for day in days}
    repository.save_checked_bars("ETF_EU", make_bars("ETF_EU", xpar, prices))
    known = datetime(2026, 9, 11, 9, 0, tzinfo=PARIS)
    repository.save_corporate_actions(
        make_actions([("ETF_EU", ActionType.SPLIT, days[2], 2.0, known)])
    )
    result = run_plan(plan, plan_runner, STRATEGY, EverySession(), days[3])
    assert result is not None
    log = log_of(plan, tmp_path)

    log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT)

    entries = [json.loads(line)["entry"] for line in log.path.read_text().splitlines()[1:]]
    assert ["corporate_actions" in entry for entry in entries] == [False, False, True, False]
    assert entries[2]["corporate_actions"] == [
        {
            "type": "SPLIT",
            "instrument_id": "ETF_EU",
            "ex_date": "2026-09-11",
            "ratio": 2.0,
            "quantity_before": 100.0,
            "quantity_after": 200.0,
        }
    ]
    assert entries[2]["fills"] == []
    assert [entry["net_equity"] for entry in entries] == [10_000.0] * 4
    # Read back and run again: the same sessions, nothing to add.
    assert log.extend(entries_of(result), git_commit=COMMIT, logged_at=AT) == []


@pytest.mark.parametrize("path", sorted(COMMITTED_LOGS.glob("*.jsonl")), ids=lambda path: path.stem)
def test_the_committed_logs_are_read_and_written_back_unchanged(path: Path) -> None:
    """The format of a logged line may gain a field, never change one that exists."""
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        logged = json.loads(line)["entry"]
        assert PaperEntry(**logged).as_dict() == logged
