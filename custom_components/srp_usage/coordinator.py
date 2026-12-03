"""Data coordinator for SRP Usage."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    PHOENIX,
    SrpAuthError,
    SrpConnectionError,
    SrpError,
    SrpUsageClient,
    UsageRow,
)
from .const import (
    BUCKETS,
    CHUNK_DAYS,
    CONF_ACCOUNT_ID,
    CONF_HISTORY_DAYS,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MIN_RECENT_DAYS,
    REFETCH_HOURS,
)
from .statistics import async_get_last_start, async_import_statistics

_LOGGER = logging.getLogger(__name__)

type SrpUsageConfigEntry = ConfigEntry[SrpUsageCoordinator]


@dataclass(frozen=True, slots=True)
class SrpUsageData:
    """Summary exposed to sensors."""

    day: date | None
    kwh: dict[str, float]
    cost: dict[str, float]
    last_data: datetime | None


def trim_trailing_empty(rows: list[UsageRow]) -> list[UsageRow]:
    """Drop trailing hours SRP has not reported yet (all zeros)."""
    end = len(rows)
    while end and rows[end - 1].kwh["total"] == 0 and rows[end - 1].cost["total"] == 0:
        end -= 1
    return rows[:end]


def summarize_day(rows: list[UsageRow], day: date) -> SrpUsageData:
    """Sum the rows that fall on local ``day``."""
    day_rows = [r for r in rows if r.start.astimezone(PHOENIX).date() == day]
    if not day_rows:
        return SrpUsageData(None, {}, {}, rows[-1].start if rows else None)
    return SrpUsageData(
        day=day,
        kwh={b: sum(r.kwh[b] for r in day_rows) for b in BUCKETS},
        cost={b: sum(r.cost[b] for r in day_rows) for b in BUCKETS},
        last_data=rows[-1].start,
    )


class SrpUsageCoordinator(DataUpdateCoordinator[SrpUsageData]):
    """Fetch SRP usage, import statistics, and summarise yesterday."""

    config_entry: SrpUsageConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SrpUsageConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=DEFAULT_SCAN_INTERVAL,
            always_update=False,
        )
        self.account_id: str = entry.data[CONF_ACCOUNT_ID]
        self.client = SrpUsageClient(
            self.account_id, entry.data["username"], entry.data["password"]
        )

    def _fetch(self, start: date, end: date) -> list[UsageRow]:
        """Fetch [start, end] in chunks. Runs in an executor thread."""
        rows: dict[datetime, UsageRow] = {}
        chunk_start = start
        while chunk_start <= end:
            chunk_end = min(chunk_start + timedelta(days=CHUNK_DAYS - 1), end)
            for row in self.client.get_usage(chunk_start, chunk_end):
                rows[row.start] = row
            chunk_start = chunk_end + timedelta(days=1)
        return [rows[k] for k in sorted(rows)]

    async def _async_update_data(self) -> SrpUsageData:
        today = dt_util.now(PHOENIX).date()
        last = await async_get_last_start(self.hass, self.account_id)
        if last is None:
            history = self.config_entry.data.get(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)
            start = today - timedelta(days=history)
        else:
            refetch = (last - timedelta(hours=REFETCH_HOURS)).astimezone(PHOENIX).date()
            start = min(refetch, today - timedelta(days=MIN_RECENT_DAYS))

        try:
            fetched = await self.hass.async_add_executor_job(self._fetch, start, today)
        except SrpAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SrpConnectionError as err:
            raise UpdateFailed(f"Cannot reach SRP: {err}") from err
        except SrpError as err:
            raise UpdateFailed(f"SRP error: {err}") from err

        rows = trim_trailing_empty(fetched)
        await async_import_statistics(self.hass, self.account_id, rows)
        return summarize_day(rows, today - timedelta(days=1))
