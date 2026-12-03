"""Setup, error handling and sensors."""

from unittest.mock import MagicMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.srp_usage.api import SrpAuthError, SrpConnectionError, SrpError

from .conftest import ACCOUNT


async def test_setup_and_unload(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    # First run has no stats yet, so it backfills history_days (7) back.
    start, end = mock_client.get_usage.call_args_list[0].args
    assert (end - start).days == 7

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_sensors(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    uid = f"{ACCOUNT}_yesterday_total_energy"
    entity_id = registry.async_get_entity_id("sensor", "srp_usage", uid)
    assert entity_id
    # 24 hours x (0.5 + 1.5) kWh
    assert float(hass.states.get(entity_id).state) == 48.0

    on_peak = registry.async_get_entity_id(
        "sensor", "srp_usage", f"{ACCOUNT}_yesterday_on_peak_energy"
    )
    assert float(hass.states.get(on_peak).state) == 12.0

    # Shoulder buckets are disabled by default.
    shoulder = registry.async_get_entity_id(
        "sensor", "srp_usage", f"{ACCOUNT}_yesterday_shoulder_energy"
    )
    assert registry.async_get(shoulder).disabled


async def test_connection_error_retries(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    mock_client.get_usage.side_effect = SrpConnectionError("down")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_srp_error_retries(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    mock_client.get_usage.side_effect = SrpError("blocked")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_auth_error_starts_reauth(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    mock_client.get_usage.side_effect = SrpAuthError("no")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler("srp_usage")
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_diagnostics_redacts(
    hass: HomeAssistant,
    mock_client: MagicMock,
    entry: MockConfigEntry,
) -> None:
    from custom_components.srp_usage.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["password"] == "**REDACTED**"
    assert diag["entry"]["username"] == "**REDACTED**"
    assert diag["entry"]["account_id"] == "**REDACTED**"
    assert diag["yesterday"]["kwh"]["total"] == 48.0


async def test_backfill_is_chunked(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "history_days": 70}
    )
    await hass.config_entries.async_setup(entry.entry_id)
    calls = [c.args for c in mock_client.get_usage.call_args_list]
    # 71 inclusive days -> 30 + 30 + 11, contiguous with no overlap or gap.
    assert [(e - s).days + 1 for s, e in calls] == [30, 30, 11]
    for (_, prev_end), (next_start, _) in zip(calls, calls[1:], strict=False):
        assert (next_start - prev_end).days == 1


async def test_incremental_window(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    from custom_components.srp_usage.api import PHOENIX
    from tests.common_helpers import wait_recorded

    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await wait_recorded(hass)
    mock_client.get_usage.reset_mock()

    await entry.runtime_data.async_refresh()
    start, end = mock_client.get_usage.call_args.args
    today = dt_util.now(PHOENIX).date()
    # Stats now end yesterday 23:00, so the refetch (48h) is clamped to the
    # minimum recent window of 3 days rather than the 7-day history.
    assert end == today
    assert start == today - timedelta(days=3)
    assert mock_client.get_usage.call_count == 1
