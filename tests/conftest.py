"""Common fixtures for the FindPop tests."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

from aiofindpop import DiscoveredDevice
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.findpop.const import DOMAIN
from homeassistant.const import CONF_HOST

from . import MOCK_HOST, MOCK_MAC, get_info


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from ``custom_components``."""


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Override async_setup_entry."""
    with patch(
        "custom_components.findpop.async_setup_entry", return_value=True
    ) as mock_setup_entry:
        yield mock_setup_entry


@pytest.fixture
def mock_findpop() -> Generator[MagicMock]:
    """Mock the FindPop client used by the integration and the config flow."""
    with (
        patch("custom_components.findpop.FindPopDevice", autospec=True) as mock_device,
        patch(
            "custom_components.findpop.config_flow.FindPopDevice",
            new=mock_device,
        ),
    ):
        client = mock_device.return_value
        client.async_update.return_value = get_info()
        yield client


@pytest.fixture
def mock_discovery() -> Generator[AsyncMock]:
    """Mock the UDP discovery reply that carries the MAC address."""
    with patch(
        "custom_components.findpop.config_flow.async_discover_devices",
        return_value={MOCK_MAC: DiscoveredDevice(mac=MOCK_MAC, host=MOCK_HOST)},
    ) as mock_discovery:
        yield mock_discovery


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return the config entry of a curtain light."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Curtain",
        unique_id=MOCK_MAC,
        data={CONF_HOST: MOCK_HOST},
        version=1,
        minor_version=1,
    )
