"""The comparison of rebuilt Yahoo closes with Euronext's, without either provider."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from scripts.check_yahoo_splits import compare_closes, report

EX_DATE = date(2026, 7, 9)
DAYS = [EX_DATE + timedelta(days=offset) for offset in (-2, -1, 0, 1)]
TRADED = [1_950.0, 1_940.0, 9.7, 9.8]


def bars(closes: list[float]) -> pd.DataFrame:
    """Return the two columns of canonical bars the comparison reads."""
    return pd.DataFrame({"session_date": DAYS, "close": closes})


def test_rebuilt_closes_that_agree_are_confirmed() -> None:
    lines, confirmed = report([(EX_DATE, 200.0)], compare_closes(bars(TRADED), bars(TRADED)))
    assert confirmed
    assert lines[-1] == "rebuilt closes: 2 checked, CONFIRMED"


def test_a_rebuilt_close_that_differs_is_named() -> None:
    rebuilt = bars([1_950.0, 1_941.0, 9.7, 9.8])
    lines, confirmed = report([(EX_DATE, 200.0)], compare_closes(rebuilt, bars(TRADED)))
    assert not confirmed
    assert lines[-1] == "rebuilt closes: 2 checked, 1 close(s) DIFFER"
    assert "2026-07-08: Yahoo rebuilt 1941.000000, Euronext 1940.000000" in lines[-2]


def test_a_history_restated_without_a_reported_split_is_not_confirmed() -> None:
    restated = bars([9.75, 9.7, 9.7, 9.8])
    lines, confirmed = report([], compare_closes(restated, bars(TRADED)))
    assert not confirmed
    assert "from 0.00500000 to 1.00000000" in lines[1]
    assert "nothing was rebuilt" in lines[-1]


def test_no_shared_session_confirms_nothing() -> None:
    held = compare_closes(bars(TRADED), bars([float("nan")] * 4))
    assert report([(EX_DATE, 200.0)], held) == (
        ["no session is held by both sources: nothing was checked"],
        False,
    )
