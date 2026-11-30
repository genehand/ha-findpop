"""The FindPop integration.

FindPop (KBD) curtain lights are ESP32 boards with a small HTTP server on port 80.
Every command is a ``POST /kbd`` without authentication, and the device has no push
channel, so this integration polls ``/getinfo?`` through a coordinator.
"""

from aiofindpop import FindPopDevice

from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .coordinator import FindPopConfigEntry, FindPopCoordinator

_PLATFORMS: list[Platform] = [Platform.LIGHT]


async def async_setup_entry(hass: HomeAssistant, entry: FindPopConfigEntry) -> bool:
    """Set up FindPop from a config entry."""
    client = FindPopDevice(entry.data[CONF_HOST], session=async_get_clientsession(hass))

    coordinator = FindPopCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, _PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FindPopConfigEntry) -> bool:
    """Unload a config entry."""
    # ``async_unload_platforms`` and not ``async_unload_platforms_or_raise``: the
    # latter only exists since Home Assistant 2026.11, and this integration also
    # supports 2026.10 (see ``hacs.json``).
    return await hass.config_entries.async_unload_platforms(entry, _PLATFORMS)
