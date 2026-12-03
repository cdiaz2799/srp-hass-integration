"""Diagnostics for SRP Usage."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_ACCOUNT_ID
from .coordinator import SrpUsageConfigEntry

TO_REDACT = {CONF_PASSWORD, CONF_USERNAME, CONF_ACCOUNT_ID}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SrpUsageConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics."""
    data = entry.runtime_data.data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "yesterday": {
            "day": data.day.isoformat() if data.day else None,
            "kwh": data.kwh,
            "cost": data.cost,
            "last_data": data.last_data.isoformat() if data.last_data else None,
        },
    }
