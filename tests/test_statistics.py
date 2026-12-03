"""Statistics import and coordinator window tests."""

from datetime import UTC, datetime, timedelta

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.srp_usage.api import PHOENIX
from custom_components.srp_usage.coordinator import (
    summarize_day,
    trim_trailing_empty,
)
from custom_components.srp_usage.statistics import (
    async_get_last_start,
    async_import_statistics,
    statistic_id,
)
from tests.common_helpers import wait_recorded

from .conftest import ACCOUNT, make_hours, make_row

START = datetime(2026, 6, 1, 0, tzinfo=PHOENIX)


async def _sums(hass: HomeAssistant, bucket: str, kind: str) -> dict[datetime, float]:
    sid = statistic_id(ACCOUNT, bucket, kind)
    result = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        START - timedelta(days=1),
        None,
        {sid},
        "hour",
        None,
        {"sum"},
    )
    return {
        datetime.fromtimestamp(r["start"], UTC): r["sum"] for r in result.get(sid, [])
    }


async def test_import_builds_running_sum(hass: HomeAssistant) -> None:
    await async_import_statistics(hass, ACCOUNT, make_hours(START, 3))
    await wait_recorded(hass)

    sums = await _sums(hass, "total", "energy")
    assert list(sums.values()) == [2.0, 4.0, 6.0]
    # Phoenix is UTC-7 year round: local midnight is 07:00 UTC.
    assert min(sums) == datetime(2026, 6, 1, 7, tzinfo=UTC)
    on_peak = await _sums(hass, "on_peak", "energy")
    assert list(on_peak.values()) == [0.5, 1.0, 1.5]
    assert await async_get_last_start(hass, ACCOUNT) == datetime(2026, 6, 1, 9, tzinfo=UTC)


async def test_overlap_corrects_and_continues_sum(hass: HomeAssistant) -> None:
    await async_import_statistics(hass, ACCOUNT, make_hours(START, 3))
    await wait_recorded(hass)

    # Re-import from hour 2 onwards: hour 2 revised (3 kWh), hour 3 is new.
    rows = [
        make_row(START + timedelta(hours=2), on_peak=1.0, off_peak=2.0),
        make_row(START + timedelta(hours=3)),
    ]
    await async_import_statistics(hass, ACCOUNT, rows)
    await wait_recorded(hass)

    sums = await _sums(hass, "total", "energy")
    # baseline after hour 1 is 4.0 -> 4+3=7, then 7+2=9
    assert list(sums.values()) == [2.0, 4.0, 7.0, 9.0]


async def test_empty_import_is_noop(hass: HomeAssistant) -> None:
    await async_import_statistics(hass, ACCOUNT, [])
    assert await async_get_last_start(hass, ACCOUNT) is None


def test_trim_trailing_empty() -> None:
    zero = make_row(START + timedelta(hours=2), on_peak=0, off_peak=0)
    rows = [*make_hours(START, 2), zero, make_row(START + timedelta(hours=3), 0, 0)]
    assert len(trim_trailing_empty(rows)) == 2
    assert trim_trailing_empty([]) == []


def test_summarize_day_uses_local_date() -> None:
    rows = make_hours(START, 24) + make_hours(START + timedelta(days=1), 2)
    summary = summarize_day(rows, START.date())
    assert summary.kwh["total"] == 48.0
    assert summary.day == START.date()
    assert summarize_day(rows, START.date() - timedelta(days=5)).day is None
    assert dt_util.now(PHOENIX).utcoffset() == timedelta(hours=-7)
