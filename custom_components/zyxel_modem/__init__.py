"""Zyxel Modem integration for Home Assistant."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ZyxelModemAPI, ZyxelModemAPIError
from .const import CONF_INTERFACE, DEFAULT_INTERFACE, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Zyxel Modem from a config entry."""
    host = entry.data[CONF_HOST]
    username = entry.data[CONF_USERNAME]
    password = entry.data[CONF_PASSWORD]
    scan_interval = entry.options.get(
        CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )
    selected_interface = entry.options.get(
        CONF_INTERFACE, entry.data.get(CONF_INTERFACE, DEFAULT_INTERFACE)
    )

    api = ZyxelModemAPI(host, username, password, selected_interface)

    # Fetch system info once at startup (model, firmware, etc)
    system_info = {}
    try:
        system_info = await api.async_get_system_info()
    except Exception as err:
        _LOGGER.warning("Could not fetch system info: %s", err)

    async def async_update_data() -> dict[str, Any]:
        """Fetch data from the modem."""
        try:
            traffic_data = await api.async_get_traffic_rate(interval_s=1.0)
            # Merge system info with traffic data
            return {**system_info, **traffic_data}
        except ZyxelModemAPIError as err:
            raise UpdateFailed(f"Error communicating with modem: {err}") from err
        except Exception as err:
            _LOGGER.exception("Unexpected error fetching modem data")
            raise UpdateFailed(f"Unexpected error: {err}") from err

    coordinator = DataUpdateCoordinator(
        hass,
        _LOGGER,
        name=DOMAIN,
        update_method=async_update_data,
        update_interval=timedelta(seconds=scan_interval),
    )

    # Fetch initial data
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "api": api,
        "coordinator": coordinator,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Register update listener for options changes
    entry.async_on_unload(entry.add_update_listener(update_listener))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        data = hass.data[DOMAIN].pop(entry.entry_id)
        await data["api"].close()

    return unload_ok


async def update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle options update."""
    await hass.config_entries.async_reload(entry.entry_id)
