"""Test the setup of the FindPop integration."""

from unittest.mock import MagicMock

from aiofindpop import FindPopConnectionError, FindPopProtocolError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant


@pytest.mark.usefixtures("mock_findpop")
async def test_load_unload(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test loading and unloading a config entry."""
    mock_config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.usefixtures("mock_findpop")
@pytest.mark.parametrize(
    "side_effect",
    [
        pytest.param(FindPopConnectionError("offline"), id="cannot_connect"),
        pytest.param(FindPopProtocolError("bad reply"), id="invalid_response"),
    ],
)
async def test_setup_retry(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
    side_effect: Exception,
) -> None:
    """Test that setup is retried when the light does not answer."""
    mock_findpop.async_update.side_effect = side_effect
    mock_config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
