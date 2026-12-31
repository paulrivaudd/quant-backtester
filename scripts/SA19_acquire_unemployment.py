"""Archive the unemployment vintages of SA19's study, without a signal or a return.

Run from the repository root, with ``--archive`` naming a NEW directory::

    uv run python scripts/SA19_acquire_unemployment.py --archive runs/sa19_unemployment_20261231

An existing archive is refused. Two things are fetched through the ALFRED
adapter and kept byte for byte:

- ``UNRATE`` as it stood on the last calendar day of every month the frozen
  design decides at the end of, a few vintages a file;
- the same series as it stands today, for the one sensitivity that measures
  the look-ahead the vintages remove.

Every vintage is then checked: its latest observation is the month before the
decision, and the observations of the longest average the design reports are
all there. One that fails removes the archive. ``coverage.json`` records each
file's hash, address, retrieval instant and vintages; it is committed as
``research/SA19/unemployment_inputs.json``. No average is computed and no rate
is compared with another here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time as clock_time
import tomllib
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from quant_backtester.data.instruments import (
    AssetType,
    DataType,
    Instrument,
    PublicationRule,
    VintagePolicy,
)
from quant_backtester.data.sources.alfred import AlfredSource
from quant_backtester.data.sources.base import ProviderUnavailable, http_get_text, utc_now
from quant_backtester.research.sa19_unemployment import (
    decision_months,
    known_rates,
    parse_vintages,
    shifted,
    vintage_day,
)

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research" / "SA19" / "trend_unemployment.toml"
VINTAGES_PER_FILE = 12
"""ALFRED serves at most twelve columns and drops the rest in silence (2026-12-31)."""
CONCURRENT_REQUESTS = 4
"""An export takes the provider about ten seconds."""
ATTEMPTS = 4
PAUSE_SECONDS = 0.5
AS_PUBLISHED = "AS_PUBLISHED"
LATEST_REVISED = "LATEST_REVISED"


def load_study(path: Path = STUDY) -> dict[str, Any]:
    """Return the frozen study configuration."""
    with path.open("rb") as stream:
        return tomllib.load(stream)


def longest_average(study: Mapping[str, Any]) -> int:
    """Return the most observations any reported configuration averages."""
    return max(
        study["strategy"]["unemployment_average_months"],
        *study["sensitivities"]["unemployment_average_months"],
    )


def unemployment(series: str, vintages: Sequence[date]) -> Instrument:
    """Return the published rate as an instrument read at the given vintages."""
    return Instrument(
        id="US_UNEMPLOYMENT",
        name="US civilian unemployment rate, seasonally adjusted",
        asset_type=AssetType.RATE,
        data_type=DataType.LEVEL,
        currency="NA",
        primary_source="ALFRED",
        source_symbol=series,
        tradable=False,
        publication_rule=PublicationRule(
            publication_time=time(8, 30),
            timezone="America/New_York",
            lag_sessions=1,
            calendar_id="XNYS",
        ),
        vintage_dates=tuple(vintages),
        vintage_policy=VintagePolicy.AS_OF_DECISION,
    )


def patient(fetch_text: Callable[[str], str], pause: float) -> Callable[[str], str]:
    """Return ``fetch_text`` spaced by ``pause`` seconds, retried while the provider is down."""

    def fetch(url: str) -> str:
        for attempt in range(ATTEMPTS):
            clock_time.sleep(pause * 4**attempt)
            try:
                return fetch_text(url)
            except ProviderUnavailable:
                if attempt == ATTEMPTS - 1:
                    raise
        raise AssertionError("unreachable")

    return fetch


def acquire(
    archive: Path,
    study: Mapping[str, Any],
    fetch_text: Callable[[str], str] = http_get_text,
    clock: Callable[[], datetime] = utc_now,
    pause: float = PAUSE_SECONDS,
) -> dict[str, Any]:
    """Fetch and check every vintage into a new archive, and return its coverage record.

    Parameters
    ----------
    archive : Path
        A new directory; an existing one is refused before anything is fetched.
    study : Mapping[str, Any]
        The frozen configuration: the series, the window and the averages.
    fetch_text : Callable[[str], str]
        Performs the HTTP GET; the shared helper by default.
    clock : Callable[[], datetime]
        The aware UTC instant of a retrieval.
    pause : float
        Seconds before each request.

    Raises
    ------
    FileExistsError
        If the archive exists.
    ValueError
        If a vintage does not end at the month before its decision, or lacks
        an observation. The archive is then removed.
    """
    archive.mkdir(parents=True, exist_ok=False)
    try:
        return _acquire_into(archive, study, patient(fetch_text, pause), clock)
    except BaseException:
        # The folder did not exist before this call; half an archive would be
        # refused as existing by the next one.
        shutil.rmtree(archive, ignore_errors=True)
        raise


def _acquire_into(
    archive: Path,
    study: Mapping[str, Any],
    fetch_text: Callable[[str], str],
    clock: Callable[[], datetime],
) -> dict[str, Any]:
    """Fill an archive that did not exist; :func:`acquire` removes it on failure."""
    series = study["series"]["unemployment_series"]
    window = study["window"]
    count = longest_average(study)
    months = decision_months(window["first_holding_month"], window["last_holding_month"])

    def fetch(
        name: str, basis: str, vintages: Sequence[date], start: date, end: date
    ) -> tuple[dict[str, Any], str]:
        bodies: list[str] = []

        def keeping(url: str) -> str:
            bodies.append(fetch_text(url))
            return bodies[-1]

        raw = AlfredSource(clock=clock, fetch_text=keeping).download(
            unemployment(series, vintages), start, end
        )
        payload = bodies[0].encode("utf-8")
        (archive / name).write_bytes(payload)
        record = {
            "file": name,
            "basis": basis,
            "url": raw.request["url"],
            "sha256": hashlib.sha256(payload).hexdigest(),
            "retrieved_at_utc": raw.retrieved_at_utc.isoformat(),
            "vintages": [day.isoformat() for day in vintages],
        }
        return record, bodies[0]

    def fetch_group(group: Sequence[date]) -> dict[str, Any]:
        days = [vintage_day(month) for month in group]
        record, text = fetch(
            f"{series}_{group[0]:%Y%m}_{group[-1]:%Y%m}.csv",
            AS_PUBLISHED,
            days,
            shifted(group[0], -count),
            group[-1],
        )
        parsed = parse_vintages(text, series, days)
        for month, day in zip(group, days, strict=True):
            known_rates(parsed[day], month, count)
        return record

    groups = [
        months[low : low + VINTAGES_PER_FILE] for low in range(0, len(months), VINTAGES_PER_FILE)
    ]
    with ThreadPoolExecutor(max_workers=CONCURRENT_REQUESTS) as pool:
        # The records come back in the order of the groups, not of the answers;
        # a failure drops the requests not yet sent.
        try:
            files = list(pool.map(fetch_group, groups))
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    today = clock().date()
    end = shifted(months[-1], -1)
    record, text = fetch(
        f"{series}_latest.csv", LATEST_REVISED, [today], shifted(months[0], -count), end
    )
    files.append(record)
    known_rates(parse_vintages(text, series, [today])[today], months[-1], len(months) + count - 1)
    coverage = {
        "archive": archive.name,
        "series": series,
        "source": study["series"]["unemployment_source"],
        "first_decision_month": f"{months[0]:%Y%m}",
        "last_decision_month": f"{months[-1]:%Y%m}",
        "decisions": len(months),
        "observations_checked_per_vintage": count,
        "files": files,
    }
    (archive / "coverage.json").write_text(json.dumps(coverage, indent=2) + "\n", encoding="utf-8")
    return coverage


def main(arguments: list[str] | None = None) -> int:
    """Archive the vintages the frozen configuration names."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--archive", type=Path, required=True)
    parsed = parser.parse_args(arguments)
    archive = parsed.archive if parsed.archive.is_absolute() else ROOT / parsed.archive
    coverage = acquire(archive, load_study())
    print(
        f"{coverage['series']}: {coverage['decisions']} vintages, decisions "
        f"{coverage['first_decision_month']} -> {coverage['last_decision_month']}, "
        f"{len(coverage['files'])} files in {archive}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
