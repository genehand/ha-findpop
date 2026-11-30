"""Config flow for the FindPop integration."""

import logging
from typing import Any, override

from aiofindpop import (
    FindPopConnectionError,
    FindPopDevice,
    FindPopProtocolError,
    async_discover_devices,
)
import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DISCOVERY_TIMEOUT, DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})


async def _async_get_unique_id(host: str) -> str:
    """Return the MAC address of the device at ``host``.

    The UDP discovery reply carries the raw MAC address, which survives an IP
    address change. When the device does not answer discovery, the host is the best
    identifier available.
    """
    try:
        devices = await async_discover_devices(
            DISCOVERY_TIMEOUT, broadcast_address=host
        )
    except FindPopConnectionError as err:
        _LOGGER.debug("Discovery failed for %s, using the host: %s", host, err)
        return host

    if not devices:
        _LOGGER.debug("%s did not answer discovery, using the host", host)
        return host

    return next(iter(devices))


class FindPopConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for FindPop."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow started by the user."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            client = FindPopDevice(host, session=async_get_clientsession(self.hass))

            try:
                info = await client.async_update()
            except FindPopConnectionError:
                errors["base"] = "cannot_connect"
            except FindPopProtocolError:
                _LOGGER.exception("Unexpected reply from %s", host)
                errors["base"] = "invalid_response"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(await _async_get_unique_id(host))
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})

                return self.async_create_entry(
                    title=info.name or host, data={CONF_HOST: host}
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )
