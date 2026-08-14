"""The Felicity Solar integration."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    FelicitySolarApi,
    FelicitySolarAuthError,
    FelicitySolarError,
    parse_tz_offset,
)
from .const import DEFAULT_SCAN_INTERVAL_MINUTES, DOMAIN

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]

type FelicitySolarConfigEntry = ConfigEntry[FelicitySolarCoordinator]


class FelicitySolarCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Fetch a snapshot for every device on the account."""

    def __init__(
        self, hass: HomeAssistant, api: FelicitySolarApi, update_interval: timedelta
    ) -> None:
        """Set up the polling loop."""
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=update_interval)
        self.api = api

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """Return ``{device_sn: {"info": ..., "snapshot": ...}}``."""
        try:
            devices = await self.api.async_get_devices()
            data: dict[str, dict[str, Any]] = {}
            for device in devices:
                serial = device.get("deviceSn")
                if not serial:
                    continue
                snapshot = await self.api.async_get_snapshot(
                    serial,
                    device.get("deviceType") or "",
                    parse_tz_offset(device.get("timeZone")),
                )
                data[serial] = {"info": device, "snapshot": snapshot}
        except FelicitySolarAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except FelicitySolarError as err:
            raise UpdateFailed(str(err)) from err
        return data


async def async_setup_entry(hass: HomeAssistant, entry: FelicitySolarConfigEntry) -> bool:
    """Set up Felicity Solar from a config entry."""
    api = FelicitySolarApi(
        async_get_clientsession(hass),
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
    )
    minutes = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES)
    coordinator = FelicitySolarCoordinator(hass, api, timedelta(minutes=minutes))
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_options_updated(
    hass: HomeAssistant, entry: FelicitySolarConfigEntry
) -> None:
    """Apply a new polling interval."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: FelicitySolarConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
