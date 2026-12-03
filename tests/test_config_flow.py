"""Config flow tests."""

from unittest.mock import MagicMock

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.srp_usage.api import (
    SrpAuthError,
    SrpConnectionError,
    SrpError,
)
from custom_components.srp_usage.const import DOMAIN

from .conftest import ACCOUNT

USER = {
    "account_id": ACCOUNT,
    "username": "user@example.com",
    "password": "hunter2",
    "history_days": 30,
}


async def _start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


async def test_user_success(hass: HomeAssistant, mock_client: MagicMock) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"SRP {ACCOUNT}"
    assert result["data"]["account_id"] == ACCOUNT
    assert result["result"].unique_id == ACCOUNT


async def test_invalid_account_id(hass: HomeAssistant, mock_client: MagicMock) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER, "account_id": "12345"}
    )
    assert result["errors"] == {"account_id": "invalid_account_id"}
    mock_client.validate.assert_not_called()


@pytest.mark.parametrize(
    ("exc", "error"),
    [
        (SrpAuthError("no"), "invalid_auth"),
        (SrpConnectionError("down"), "cannot_connect"),
        (SrpError("blocked"), "unknown"),
    ],
)
async def test_errors_then_recovery(
    hass: HomeAssistant, mock_client: MagicMock, exc: Exception, error: str
) -> None:
    mock_client.validate.side_effect = exc
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_client.validate.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_duplicate_aborts(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(
    hass: HomeAssistant, mock_client: MagicMock, entry: MockConfigEntry
) -> None:
    entry.add_to_hass(hass)
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    mock_client.validate.side_effect = SrpAuthError("no")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "u", "password": "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    mock_client.validate.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "u2", "password": "good"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "good"
    assert entry.data["username"] == "u2"
