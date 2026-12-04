"""Test the FindPop light platform."""

from unittest.mock import MagicMock, patch

from aiofindpop import FindPopConnectionError
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.findpop.effects import FindPopEffect, MaskLayer, RgbLayer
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
    """Test a mask effect is pushed as one 1-bit container per layer."""
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Ghost")

    mock_findpop.async_set_layers.assert_awaited_once()
    containers = mock_findpop.async_set_layers.await_args.args[0]
    kwargs = mock_findpop.async_set_layers.await_args.kwargs
    # Ghost is a three layer stack: each layer is its own type 1 container.
    assert len(containers) == 3
    assert all(container[:3] == bytes([1, 44, 2]) for container in containers)
    assert all(len(container) == 3 + 44 * 56 for container in containers)
    assert kwargs["colors"] == []  # an empty slot list lets the programs paint
    assert kwargs["color_slots"] is True
    assert isinstance(kwargs["template"], list)
    assert len(kwargs["template"]) == 3
    mock_findpop.async_set_masks.assert_not_awaited()
    mock_findpop.async_set_pixels.assert_not_awaited()
    mock_findpop.async_turn_on.assert_not_awaited()
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] == "Ghost"


@pytest.mark.usefixtures("mock_findpop")
async def test_color_program_reaches_the_device(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test an effect's own colour template is passed through, not the flat one.

    The bundled effects animate their colour with a device-side program in ``c``; the
    library would otherwise send its solid-colour template and every effect would play
    in one colour.
    """
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "Christmas")

    mock_findpop.async_set_layers.assert_awaited_once()
    kwargs = mock_findpop.async_set_layers.await_args.kwargs
    assert kwargs["template"] is not None
    assert kwargs["template"].startswith("bit")
    # A still asset (the tree silhouette) is one frame; its program animates it.
    container = mock_findpop.async_set_layers.await_args.args[0][0]
    assert container[:3] == bytes([1, 1, 2])
    assert hass.states.get(ENTITY_ID).attributes[ATTR_EFFECT] == "Christmas"


@pytest.mark.usefixtures("mock_findpop")
async def test_effect_keeps_its_own_pacing(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test the vendor's frame count and hold are replayed unchanged.

    CountDown is the reference the app was matched against: 108 bundled frames at hold
    2, a ~5 s loop.
    """
    await _async_setup(hass, mock_config_entry)
    await _async_play_effect(hass, mock_findpop, "CountDown")

    mock_findpop.async_set_layers.assert_awaited_once()
    container = mock_findpop.async_set_layers.await_args.args[0][0]
    assert container[:3] == bytes([1, 108, 2])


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
    mock_findpop.async_set_layers.assert_not_awaited()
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


@pytest.mark.usefixtures("mock_findpop")
async def test_rgb_effect_is_pushed_as_pixels(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test an RGB24 effect takes the pixel path, with its own colours.

    RGB24 layers carry their colour per pixel, so they get a type 5 container and no
    colour slot wrapper at all: a slot colour can race the frames.
    """
    rgb = FindPopEffect(
        name="RgbThing",
        layers=(RgbLayer(frames=(bytes(441 * 3),), frame_hold=4),),
        templates=("bitAAAA==",),
    )
    with patch("custom_components.findpop.light.load_effects", return_value=(rgb,)):
        await _async_setup(hass, mock_config_entry)
        await _async_play_effect(hass, mock_findpop, "RgbThing")

    mock_findpop.async_set_layers.assert_awaited_once()
    containers = mock_findpop.async_set_layers.await_args.args[0]
    kwargs = mock_findpop.async_set_layers.await_args.kwargs
    assert containers[0][:3] == bytes([5, 1, 4])
    assert kwargs["template"] == "bitAAAA=="
    assert kwargs["color_slots"] is False
    assert kwargs["colors"] is None
    mock_findpop.async_set_masks.assert_not_awaited()
    mock_findpop.async_set_pixels.assert_not_awaited()


@pytest.mark.usefixtures("mock_findpop")
async def test_mixed_stack_keeps_the_slot_wrapper(
    hass: HomeAssistant, mock_findpop: MagicMock, mock_config_entry: MockConfigEntry
) -> None:
    """Test a stack of a mask layer and an RGB24 layer still asks for slots.

    The mask layer needs the ``e`` wrapper (empty, so the programs paint) while the
    RGB24 layer ignores it, so the packet carries it whenever any layer is a mask.
    """
    mixed = FindPopEffect(
        name="Mixed",
        layers=(
            MaskLayer(frames=(frozenset({0}),), frame_hold=2),
            RgbLayer(frames=(bytes(441 * 3),), frame_hold=2),
        ),
        templates=("bitAAAA==", "bitBBBB=="),
    )
    with patch("custom_components.findpop.light.load_effects", return_value=(mixed,)):
        await _async_setup(hass, mock_config_entry)
        await _async_play_effect(hass, mock_findpop, "Mixed")

    containers = mock_findpop.async_set_layers.await_args.args[0]
    kwargs = mock_findpop.async_set_layers.await_args.kwargs
    assert [container[0] for container in containers] == [1, 5]
    assert kwargs["colors"] == []
    assert kwargs["color_slots"] is True
    assert kwargs["template"] == ["bitAAAA==", "bitBBBB=="]
