"""Test the FindPop light platform."""

from unittest.mock import MagicMock

from aiofindpop import FindPopConnectionError
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_EFFECT_LIST,
    ATTR_RGB_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    LightEntityFeature,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import get_info

ENTITY_ID = "light.curtain"


async def _async_setup(hass: HomeAssistant, mock_config_entry: MockConfigEntry) -> None:
    """Set up the config entry."""
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("mock_findpop")
async def test_entities(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the light entity and its registry entry."""
    await _async_setup(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("mock_findpop")
async def test_state(hass: HomeAssistant, mock_config_entry: MockConfigEntry) -> None:
    """Test the state, brightness and color are read from the device."""
    await _async_setup(hass, mock_config_entry)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes[ATTR_RGB_COLOR] == (30, 144, 255)
    assert state.attributes["brightness"] == round(50 * 255 / 100)


@pytest.mark.usefixtures("mock_findpop")
async def test_state_without_color(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test a device in effect mode, which reports no color."""
    mock_findpop.async_update.return_value = get_info(hexColor=None)
    await _async_setup(hass, mock_config_entry)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes[ATTR_RGB_COLOR] is None


@pytest.mark.usefixtures("mock_findpop")
@pytest.mark.parametrize("hex_color", ["#12", "#gggggg", "1e90ff00"])
async def test_malformed_color_is_ignored(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
    hex_color: str,
) -> None:
    """Test an unparsable color does not break the entity."""
    mock_findpop.async_update.return_value = get_info(hexColor=hex_color)
    await _async_setup(hass, mock_config_entry)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.attributes[ATTR_RGB_COLOR] is None


@pytest.mark.usefixtures("mock_findpop")
async def test_turn_on_with_color_and_brightness(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test color and brightness are sent to the device."""
    await _async_setup(hass, mock_config_entry)
    mock_findpop.async_update.return_value = get_info(hexColor="#ff0000", brightness=50)

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_RGB_COLOR: (255, 0, 0), "brightness": 128},
        blocking=True,
    )

    mock_findpop.async_set_color.assert_awaited_once_with("#ff0000")
    mock_findpop.async_set_brightness.assert_awaited_once_with(50)
    mock_findpop.async_turn_on.assert_not_awaited()


@pytest.mark.usefixtures("mock_findpop")
async def test_turn_on_when_off(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test turning on a light that is off sends a power command."""
    mock_findpop.async_update.return_value = get_info(power=1)
    await _async_setup(hass, mock_config_entry)
    mock_findpop.async_update.return_value = get_info()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_ID},
        blocking=True,
    )

    mock_findpop.async_turn_on.assert_awaited_once()
    assert hass.states.get(ENTITY_ID).state == STATE_ON


@pytest.mark.usefixtures("mock_findpop")
async def test_turn_off(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test turning the light off."""
    await _async_setup(hass, mock_config_entry)
    mock_findpop.async_update.return_value = get_info(power=1)

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: ENTITY_ID},
        blocking=True,
    )

    mock_findpop.async_turn_off.assert_awaited_once()
    assert hass.states.get(ENTITY_ID).state == STATE_OFF


@pytest.mark.usefixtures("mock_findpop")
async def test_becomes_unavailable(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the entity is unavailable when the device stops answering."""
    await _async_setup(hass, mock_config_entry)

    coordinator = mock_config_entry.runtime_data
    mock_findpop.async_update.side_effect = FindPopConnectionError("offline")
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get(ENTITY_ID).state == STATE_UNAVAILABLE


@pytest.mark.usefixtures("mock_findpop")
async def test_platform_loaded(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the light platform is the only platform loaded."""
    await _async_setup(hass, mock_config_entry)

    assert hass.states.async_entity_ids(Platform.LIGHT) == [ENTITY_ID]


async def _async_play_effect(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    effect: str,
) -> None:
    """Play an effect and leave the device reporting image mode."""
    mock_findpop.async_update.return_value = get_info(hexColor=None)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_EFFECT: effect},
        blocking=True,
    )


@pytest.mark.usefixtures("mock_findpop")
async def test_effect_list(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the bundled effects are offered as light effects."""
    await _async_setup(hass, mock_config_entry)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.attributes[ATTR_SUPPORTED_FEATURES] & LightEntityFeature.EFFECT
    effects = state.attributes[ATTR_EFFECT_LIST]
    assert "Ghost" in effects
    assert "Christmas" in effects
    assert effects == sorted(effects, key=str.casefold)
    assert state.attributes[ATTR_EFFECT] is None


@pytest.mark.usefixtures("mock_findpop")
async def test_effect_on_other_panel_is_not_offered(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test effects are withheld from a device whose panel the masks do not fit."""
    mock_findpop.async_update.return_value = get_info(leds=[882])
    await _async_setup(hass, mock_config_entry)

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert not state.attributes[ATTR_SUPPORTED_FEATURES] & LightEntityFeature.EFFECT
    assert ATTR_EFFECT_LIST not in state.attributes


@pytest.mark.usefixtures("mock_findpop")
async def test_mask_effect(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test a mask effect is pushed as LED indices plus its colour slots."""
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Ghost")

    mock_findpop.async_set_masks.assert_awaited_once()
    frames = mock_findpop.async_set_masks.await_args.args[0]
    colors = mock_findpop.async_set_masks.await_args.kwargs["colors"]
    assert mock_findpop.async_set_masks.await_args.kwargs["frame_repeat"] == 2
    assert len(frames) == 43
    assert all(0 <= led < 441 for frame in frames for led in frame)
    assert colors == [[[[0, [0, 1]]], "#00ffff", 0]]
    mock_findpop.async_set_pixels.assert_not_awaited()
    mock_findpop.async_turn_on.assert_not_awaited()
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] == "Ghost"


@pytest.mark.usefixtures("mock_findpop")
async def test_rgb_effect(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test an RGB24 effect is pushed as pixel frames."""
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Christmas")

    mock_findpop.async_set_pixels.assert_awaited_once()
    frames = mock_findpop.async_set_pixels.await_args.args[0]
    assert mock_findpop.async_set_pixels.await_args.kwargs["frame_repeat"] == 2
    assert len(frames) == 44
    assert all(len(frame) == 441 * 3 for frame in frames)
    mock_findpop.async_set_masks.assert_not_awaited()
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] == "Christmas"


@pytest.mark.usefixtures("mock_findpop")
async def test_unknown_effect_is_ignored(
    hass: HomeAssistant,
    mock_findpop: MagicMock,
    mock_config_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test an effect name outside the list is logged and skipped."""
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Nope")

    assert "Unknown FindPop effect: Nope" in caplog.text
    mock_findpop.async_set_masks.assert_not_awaited()
    mock_findpop.async_set_pixels.assert_not_awaited()
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] is None


@pytest.mark.usefixtures("mock_findpop")
async def test_color_stops_the_effect(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test a color command cancels the effect, which would otherwise swallow it."""
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Ghost")

    mock_findpop.async_update.return_value = get_info(hexColor="#00ff00")
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_RGB_COLOR: (0, 255, 0)},
        blocking=True,
    )

    mock_findpop.async_cancel_effect.assert_awaited_once()
    mock_findpop.async_set_color.assert_awaited_once_with("#00ff00")
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] is None


@pytest.mark.usefixtures("mock_findpop")
async def test_brightness_keeps_the_effect(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test the device dims a running effect, so brightness does not cancel it."""
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Ghost")

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_BRIGHTNESS: 26},
        blocking=True,
    )

    mock_findpop.async_cancel_effect.assert_not_awaited()
    mock_findpop.async_set_brightness.assert_awaited_once_with(10)
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] == "Ghost"


@pytest.mark.usefixtures("mock_findpop")
async def test_turn_off_stops_the_effect(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test turning off cancels the effect so it cannot resume on the next turn-on."""
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Ghost")

    mock_findpop.async_update.return_value = get_info(power=1, hexColor=None)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_OFF,
        {ATTR_ENTITY_ID: ENTITY_ID},
        blocking=True,
    )

    mock_findpop.async_cancel_effect.assert_awaited_once()
    mock_findpop.async_turn_off.assert_awaited_once()
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] is None
