"""Import SRP hourly usage as external long-term statistics."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import EnergyConverter

from .api import UsageRow
from .const import BUCKET_LABELS, BUCKETS, DOMAIN

KINDS = ("energy", "cost")
# How far back to look for the running-sum baseline before a re-import.
BASELINE_LOOKBACK = timedelta(days=30)


def statistic_id(account_id: str, bucket: str, kind: str) -> str:
    """Return the external statistic id for a bucket and kind."""
    return f"{DOMAIN}:{account_id}_{bucket}_{kind}"


def all_statistic_ids(account_id: str) -> list[str]:
    """Return every statistic id this integration writes for an account."""
    return [statistic_id(account_id, b, k) for b in BUCKETS for k in KINDS]


async def async_get_last_start(hass: HomeAssistant, account_id: str) -> datetime | None:
    """Return the start of the newest imported hour, or None if never imported."""
    sid = statistic_id(account_id, "total", "energy")
    result = await get_instance(hass).async_add_executor_job(
        get_last_statistics, hass, 1, sid, True, {"sum"}
    )
    if not (rows := result.get(sid)):
        return None
    return datetime.fromtimestamp(rows[0]["start"], UTC)


def _baseline_sums(
    hass: HomeAssistant, ids: set[str], before: datetime
) -> dict[str, float]:
    """Return the last known running sum strictly before ``before``."""
    result = statistics_during_period(
        hass, before - BASELINE_LOOKBACK, before, ids, "hour", None, {"sum"}
    )
    baselines: dict[str, float] = {}
    for sid, rows in result.items():
        if rows and rows[-1].get("sum") is not None:
            baselines[sid] = float(rows[-1]["sum"])
    return baselines


def _metadata(account_id: str, bucket: str, kind: str) -> StatisticMetaData:
    label = BUCKET_LABELS[bucket]
    if kind == "energy":
        return StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"SRP {label} energy",
            source=DOMAIN,
            statistic_id=statistic_id(account_id, bucket, kind),
            unit_class=EnergyConverter.UNIT_CLASS,
            unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        )
    return StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name=f"SRP {label} cost",
        source=DOMAIN,
        statistic_id=statistic_id(account_id, bucket, kind),
        unit_class=None,
        unit_of_measurement="USD",
    )


async def async_import_statistics(
    hass: HomeAssistant, account_id: str, rows: list[UsageRow]
) -> None:
    """Import ``rows`` (sorted, hourly) as running-sum statistics.

    Rows overwrite any existing statistic with the same hour, so re-importing an
    overlapping window corrects late revisions. The running sum is continued
    from the last stored value before the first row.
    """
    if not rows:
        return
    ids = set(all_statistic_ids(account_id))
    baselines = await get_instance(hass).async_add_executor_job(
        _baseline_sums, hass, ids, rows[0].start
    )
    for bucket in BUCKETS:
        for kind in KINDS:
            sid = statistic_id(account_id, bucket, kind)
            running = baselines.get(sid, 0.0)
            data: list[StatisticData] = []
            for row in rows:
                running += (row.kwh if kind == "energy" else row.cost)[bucket]
                data.append(StatisticData(start=row.start, sum=round(running, 6)))
            async_add_external_statistics(hass, _metadata(account_id, bucket, kind), data)
