"""Config flow for SRP Usage."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from .api import (
    SrpAuthError,
    SrpConnectionError,
    SrpError,
    SrpUsageClient,
    is_valid_account_id,
)
from .const import (
    CONF_ACCOUNT_ID,
    CONF_HISTORY_DAYS,
    DEFAULT_HISTORY_DAYS,
    DOMAIN,
    MAX_HISTORY_DAYS,
)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ACCOUNT_ID): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Required(CONF_HISTORY_DAYS, default=DEFAULT_HISTORY_DAYS): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=MAX_HISTORY_DAYS)
        ),
    }
)
REAUTH_SCHEMA = vol.Schema(
    {vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str}
)


class SrpUsageConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SRP Usage."""

    VERSION = 1

    async def _async_validate(
        self, account_id: str, username: str, password: str
    ) -> str | None:
        """Return an error key, or None if the credentials work."""
        client = SrpUsageClient(account_id, username, password)
        try:
            await self.hass.async_add_executor_job(client.validate)
        except SrpAuthError:
            return "invalid_auth"
        except SrpConnectionError:
            return "cannot_connect"
        except SrpError:
            return "unknown"
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            account_id = user_input[CONF_ACCOUNT_ID].strip()
            if not is_valid_account_id(account_id):
                errors[CONF_ACCOUNT_ID] = "invalid_account_id"
            else:
                await self.async_set_unique_id(account_id)
                self._abort_if_unique_id_configured()
                error = await self._async_validate(
                    account_id, user_input[CONF_USERNAME], user_input[CONF_PASSWORD]
                )
                if error is None:
                    return self.async_create_entry(
                        title=f"SRP {account_id}",
                        data={**user_input, CONF_ACCOUNT_ID: account_id},
                    )
                errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for new credentials."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            error = await self._async_validate(
                entry.data[CONF_ACCOUNT_ID],
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            if error is None:
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                REAUTH_SCHEMA, {CONF_USERNAME: entry.data[CONF_USERNAME]}
            ),
            errors=errors,
        )
