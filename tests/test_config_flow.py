"""Test the FindPop config flow."""

from unittest.mock import AsyncMock, MagicMock

from aiofindpop import FindPopConnectionError, FindPopProtocolError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.findpop.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from . import MOCK_HOST, MOCK_MAC, get_info


@pytest.mark.usefixtures("mock_setup_entry", "mock_findpop", "mock_discovery")
async def test_user_flow(hass: HomeAssistant) -> None:
    """Test adding a curtain light."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: MOCK_HOST}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Curtain"
    assert result["data"] == {CONF_HOST: MOCK_HOST}
    assert result["result"].unique_id == MOCK_MAC


@pytest.mark.usefixtures("mock_setup_entry", "mock_findpop", "mock_discovery")
async def test_user_flow_without_name(
    hass: HomeAssistant, mock_findpop: MagicMock
) -> None:
    """Test the host becomes the title when the device reports no name."""
    mock_findpop.async_update.return_value = get_info(name=None)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: MOCK_HOST}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == MOCK_HOST


@pytest.mark.usefixtures("mock_setup_entry", "mock_findpop", "mock_discovery")
@pytest.mark.parametrize(
    ("side_effect", "error"),
    [
        pytest.param(
            FindPopConnectionError("boom"), "cannot_connect", id="cannot_connect"
        ),
        pytest.param(
            FindPopProtocolError("boom"), "invalid_response", id="invalid_response"
        ),
        pytest.param(Exception("boom"), "unknown", id="unknown"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    side_effect: Exception,
    error: str,
) -> None:
    """Test every error the form can show, and that the flow recovers."""
    mock_findpop.async_update.side_effect = side_effect

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: MOCK_HOST}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_findpop.async_update.side_effect = None
    mock_findpop.async_update.return_value = get_info()

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: MOCK_HOST}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == MOCK_MAC


@pytest.mark.usefixtures("mock_findpop")
async def test_unique_id_falls_back_to_host(
    hass: HomeAssistant, mock_discovery: AsyncMock
) -> None:
    """Test the host is the unique ID when discovery gets no reply."""
    mock_discovery.return_value = {}

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: MOCK_HOST}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == MOCK_HOST


@pytest.mark.usefixtures("mock_findpop")
async def test_unique_id_falls_back_when_discovery_fails(
    hass: HomeAssistant, mock_discovery: AsyncMock
) -> None:
    """Test the host is the unique ID when discovery cannot run at all."""
    mock_discovery.side_effect = FindPopConnectionError("no broadcast")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: MOCK_HOST}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == MOCK_HOST


@pytest.mark.usefixtures("mock_setup_entry", "mock_findpop", "mock_discovery")
async def test_already_configured(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the same light cannot be added twice, and its host is updated."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.99"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert mock_config_entry.data[CONF_HOST] == "192.0.2.99"
