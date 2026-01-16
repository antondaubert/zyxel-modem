"""Config flow for Zyxel Modem integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResult
import homeassistant.helpers.config_validation as cv

from .api import ZyxelModemAPI, ZyxelModemAPIError
from .const import DEFAULT_HOST, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class ZyxelModemConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Zyxel Modem."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST]
            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]
            scan_interval = user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ifname_contains = user_input.get("ifname_contains")

            # Test the connection
            api = ZyxelModemAPI(host, username, password, ifname_contains)
            try:
                # Try to login and get traffic data
                await api.async_login()
                await api.async_get_traffic_rate(interval_s=1.0)

                await api.close()

                # Create unique ID from host
                await self.async_set_unique_id(host)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=f"Zyxel Modem ({host})",
                    data={
                        CONF_HOST: host,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                        CONF_SCAN_INTERVAL: scan_interval,
                        "ifname_contains": ifname_contains,
                    },
                )
            except ZyxelModemAPIError as err:
                error_msg = str(err).lower()
                if "connection" in error_msg or "timeout" in error_msg:
                    _LOGGER.error("Connection failed: %s", err)
                    errors["base"] = "cannot_connect"
                elif "http" in error_msg and ("401" in error_msg or "403" in error_msg):
                    _LOGGER.error("Authentication failed: %s", err)
                    errors["base"] = "auth_failed"
                else:
                    _LOGGER.error("API error: %s", err)
                    errors["base"] = "auth_failed"
            except Exception as err:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected error during setup: %s", err)
                errors["base"] = "cannot_connect"
            finally:
                await api.close()

        data_schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=DEFAULT_HOST): cv.string,
                vol.Required(CONF_USERNAME, default="admin"): cv.string,
                vol.Required(CONF_PASSWORD): cv.string,
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                ): vol.All(vol.Coerce(int), vol.Range(min=5, max=300)),
                vol.Optional("ifname_contains"): cv.string,
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=data_schema,
            errors=errors,
            description_placeholders={
                "host": DEFAULT_HOST,
            },
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> ZyxelModemOptionsFlow:
        """Get the options flow for this handler."""
        return ZyxelModemOptionsFlow(config_entry)


class ZyxelModemOptionsFlow(config_entries.OptionsFlow):
    """Handle options flow for Zyxel Modem."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize options flow."""
        self.config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_scan_interval = self.config_entry.options.get(
            CONF_SCAN_INTERVAL,
            self.config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL, default=current_scan_interval
                    ): vol.All(vol.Coerce(int), vol.Range(min=5, max=300)),
                }
            ),
        )
