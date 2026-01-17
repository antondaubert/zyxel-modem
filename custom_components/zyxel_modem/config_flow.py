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
from .const import CONF_INTERFACE, DEFAULT_HOST, DEFAULT_INTERFACE, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class ZyxelModemConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Zyxel Modem."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._host: str | None = None
        self._username: str | None = None
        self._password: str | None = None
        self._scan_interval: int = DEFAULT_SCAN_INTERVAL
        self._available_interfaces: list[str] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step - credentials."""
        errors: dict[str, str] = {}

        if user_input is not None:
            self._host = user_input[CONF_HOST]
            self._username = user_input[CONF_USERNAME]
            self._password = user_input[CONF_PASSWORD]
            self._scan_interval = user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

            # Test the connection and get available interfaces
            api = ZyxelModemAPI(self._host, self._username, self._password, DEFAULT_INTERFACE)
            try:
                # Try to login
                await api.async_login()
                
                # Get available interfaces from the modem
                self._available_interfaces = await api.async_get_available_interfaces()
                
                await api.close()

                if not self._available_interfaces:
                    errors["base"] = "no_interfaces"
                else:
                    # Move to interface selection step
                    return await self.async_step_interface()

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
                vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
                vol.Required(CONF_USERNAME, default="admin"): str,
                vol.Required(CONF_PASSWORD): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL
                ): vol.All(vol.Coerce(int), vol.Range(min=5, max=300)),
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

    async def async_step_interface(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the interface selection step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            selected_interface = user_input[CONF_INTERFACE]

            # Test the connection with selected interface
            api = ZyxelModemAPI(self._host, self._username, self._password, selected_interface)
            try:
                await api.async_login()
                # Test getting traffic data with the selected interface
                await api.async_get_traffic_rate(interval_s=1.0)
                await api.close()

                # Create unique ID from host
                await self.async_set_unique_id(self._host)
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=f"Zyxel Modem ({self._host})",
                    data={
                        CONF_HOST: self._host,
                        CONF_USERNAME: self._username,
                        CONF_PASSWORD: self._password,
                        CONF_SCAN_INTERVAL: self._scan_interval,
                        CONF_INTERFACE: selected_interface,
                    },
                )
            except ZyxelModemAPIError as err:
                _LOGGER.error("Failed to verify interface: %s", err)
                errors["base"] = "interface_error"
            except Exception as err:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected error during interface test: %s", err)
                errors["base"] = "unknown"
            finally:
                await api.close()

        # Determine default interface (prefer ptm0.2 if available, otherwise first one)
        default_interface = DEFAULT_INTERFACE
        if self._available_interfaces:
            if DEFAULT_INTERFACE in self._available_interfaces:
                default_interface = DEFAULT_INTERFACE
            else:
                default_interface = self._available_interfaces[0]

        data_schema = vol.Schema(
            {
                vol.Required(CONF_INTERFACE, default=default_interface): vol.In(
                    self._available_interfaces
                ),
            }
        )

        return self.async_show_form(
            step_id="interface",
            data_schema=data_schema,
            errors=errors,
            description_placeholders={
                "interfaces": ", ".join(self._available_interfaces),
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
        current_interface = self.config_entry.options.get(
            CONF_INTERFACE,
            self.config_entry.data.get(CONF_INTERFACE, DEFAULT_INTERFACE),
        )

        # Fetch available interfaces from modem
        host = self.config_entry.data[CONF_HOST]
        username = self.config_entry.data[CONF_USERNAME]
        password = self.config_entry.data[CONF_PASSWORD]
        
        available_interfaces = []
        try:
            api = ZyxelModemAPI(host, username, password, current_interface)
            await api.async_login()
            available_interfaces = await api.async_get_available_interfaces()
            await api.close()
        except Exception as err:
            _LOGGER.warning("Failed to fetch available interfaces: %s", err)
            # Fall back to text input if we can't fetch interfaces
            return self.async_show_form(
                step_id="init",
                data_schema=vol.Schema(
                    {
                        vol.Optional(
                            CONF_SCAN_INTERVAL, default=current_scan_interval
                        ): vol.All(vol.Coerce(int), vol.Range(min=5, max=300)),
                        vol.Optional(
                            CONF_INTERFACE, default=current_interface
                        ): str,
                    }
                ),
            )

        # Ensure current interface is in the list
        if current_interface not in available_interfaces and available_interfaces:
            available_interfaces.append(current_interface)
            available_interfaces.sort()

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_SCAN_INTERVAL, default=current_scan_interval
                    ): vol.All(vol.Coerce(int), vol.Range(min=5, max=300)),
                    vol.Optional(
                        CONF_INTERFACE, default=current_interface
                    ): vol.In(available_interfaces) if available_interfaces else str,
                }
            ),
        )
