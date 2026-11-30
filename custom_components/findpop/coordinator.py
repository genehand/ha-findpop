"""Coordinator for the FindPop integration."""

import logging
from typing import override

from aiofindpop import (
    FindPopConnectionError,
    FindPopDevice,
    FindPopInfo,
    FindPopProtocolError,
)

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type FindPopConfigEntry = ConfigEntry[FindPopCoordinator]


class FindPopCoordinator(DataUpdateCoordinator[FindPopInfo]):
    """Poll the state of a FindPop curtain light."""

    config_entry: FindPopConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: FindPopConfigEntry,
        client: FindPopDevice,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        # The config flow stores the MAC address as unique ID, because the IP
        # address changes. Older entries fall back to the host.
        self.device_id: str = config_entry.unique_id or config_entry.data[CONF_HOST]

    @override
    async def _async_update_data(self) -> FindPopInfo:
        """Fetch the device state with ``/getinfo?``."""
        try:
            return await self.client.async_update()
        except FindPopConnectionError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err
        except FindPopProtocolError as err:
            # The device answered, but not with what the protocol specifies. This
            # usually means a firmware change, so it is worth logging in full.
            _LOGGER.debug("Unexpected reply from %s: %s", self.device_id, err)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="invalid_response",
                translation_placeholders={"error": str(err)},
            ) from err
