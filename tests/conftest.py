"""Fixtures for SRP Usage tests."""

from collections.abc import Generator
from datetime import UTC, datetime, time, timedelta
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.srp_usage.api import PHOENIX, UsageRow
from custom_components.srp_usage.const import BUCKETS, DOMAIN

ACCOUNT = "123456789"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Allow loading from custom_components."""


@pytest.fixture(autouse=True)
async def _recorder(recorder_mock):
    """Entry setup depends on the recorder."""


def make_row(start: datetime, on_peak=0.5, off_peak=1.5) -> UsageRow:
    """Build an hour with two TOU buckets filled in."""
    kwh = dict.fromkeys(BUCKETS, 0.0)
    cost = dict.fromkeys(BUCKETS, 0.0)
    kwh.update(on_peak=on_peak, off_peak=off_peak, total=on_peak + off_peak)
    cost.update(on_peak=on_peak * 0.2, off_peak=off_peak * 0.07)
    cost["total"] = cost["on_peak"] + cost["off_peak"]
    return UsageRow(start=start.astimezone(UTC), kwh=kwh, cost=cost)


def make_hours(first_local: datetime, count: int, **kw) -> list[UsageRow]:
    """``count`` consecutive hourly rows starting at ``first_local``."""
    return [make_row(first_local + timedelta(hours=i), **kw) for i in range(count)]


def yesterday_midnight() -> datetime:
    """Local midnight at the start of yesterday (Phoenix)."""
    from homeassistant.util import dt as dt_util

    day = dt_util.now(PHOENIX).date() - timedelta(days=1)
    return datetime.combine(day, time.min, tzinfo=PHOENIX)


@pytest.fixture
def entry() -> MockConfigEntry:
    """A config entry for the test account."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=ACCOUNT,
        data={
            "account_id": ACCOUNT,
            "username": "user@example.com",
            "password": "hunter2",
            "history_days": 7,
        },
    )


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Patch the client where the coordinator and config flow import it."""
    with (
        patch("custom_components.srp_usage.coordinator.SrpUsageClient") as cls,
        patch("custom_components.srp_usage.config_flow.SrpUsageClient", cls),
    ):
        client = cls.return_value
        client.validate.return_value = None
        client.get_usage.return_value = make_hours(yesterday_midnight(), 24)
        yield client
