"""Test the bundled effect catalogue."""

import base64
import json
import zlib

import pytest

from custom_components.findpop import effects as effects_module
from custom_components.findpop.effects import (
    PANEL_LEDS,
    PANEL_WIDTH,
    FindPopEffect,
    MaskLayer,
    RgbLayer,
    load_effects,
)


@pytest.fixture(scope="module")
def effects() -> dict[str, FindPopEffect]:
    """Return the bundled effects by name."""
    return {effect.name: effect for effect in load_effects()}


def _mask_layers(effect: FindPopEffect) -> list[MaskLayer]:
    """Return the effect's mask layers."""
    return [layer for layer in effect.layers if isinstance(layer, MaskLayer)]


def test_load_effects_is_cached() -> None:
    """Test the catalogue is decoded once per process."""
    assert load_effects() is load_effects()


def test_catalogue_is_sorted(effects: dict[str, FindPopEffect]) -> None:
    """Test effects are listed in name order, so the dropdown is stable."""
    names = [effect.name for effect in load_effects()]
    assert names == sorted(names, key=str.casefold)
    assert len(names) == len(set(names))


def test_known_effects_are_vendored(effects: dict[str, FindPopEffect]) -> None:
    """Test the app's own effects are present, by the name the app shows."""
    assert _mask_layers(effects["Ghost"])
    assert _mask_layers(effects["Christmas"])
    assert _mask_layers(effects["CountDown"])


def test_every_effect_has_frames(effects: dict[str, FindPopEffect]) -> None:
    """Test each layer carries frames the container header can address.

    Types 1 and 5 keep the count in one header byte, so 255 is the ceiling: an effect
    over it is refused by the library when it is selected, not merely slow.
    """
    for effect in effects.values():
        assert effect.layers, effect.name
        for layer in effect.layers:
            assert 1 <= len(layer.frames) <= 0xFF, effect.name
            assert 1 <= layer.frame_hold <= 0xFF, effect.name


def test_frames_fit_the_panel(effects: dict[str, FindPopEffect]) -> None:
    """Test no frame addresses an LED the curtain does not have."""
    for effect in effects.values():
        for layer in effect.layers:
            if isinstance(layer, MaskLayer):
                assert all(isinstance(frame, frozenset) for frame in layer.frames), (
                    effect.name
                )
                assert all(
                    0 <= led < PANEL_LEDS for frame in layer.frames for led in frame
                ), effect.name
            else:
                assert all(len(frame) == PANEL_LEDS * 3 for frame in layer.frames), (
                    effect.name
                )


def test_effects_are_stacks_of_layers(effects: dict[str, FindPopEffect]) -> None:
    """Test the stacks the app draws are vendored whole.

    A bundled effect is a stack: Wreath is a green ring plus a red bow, Lollipop a
    candy plus a stick. Sending only the first layer paints half the picture, which is
    what the first vendoring did.
    """
    wreath = _mask_layers(effects["Wreath"])
    assert len(wreath) == 2
    assert all(len(layer.frames) == 1 for layer in wreath)
    ring, bow = (layer.frames[0] for layer in wreath)
    assert ring != bow
    # The ring surrounds the bow, which sits at the top: neither covers the other.
    assert len(ring) > len(bow)
    # The bow hangs on the top of the wreath; the ring reaches the bottom of the panel.
    bow_bottom = max(led // PANEL_WIDTH for led in bow)
    ring_bottom = max(led // PANEL_WIDTH for led in ring)
    assert bow_bottom < ring_bottom
    assert any(len(effect.layers) == 3 for effect in effects.values())


def test_mask_colours_do_not_override_the_program(
    effects: dict[str, FindPopEffect],
) -> None:
    """Test a vendored effect carries no colour slot list, the shape the app sends.

    The app's play path always sends ``e`` as the effect's diyParam with its ``c``
    replaced by the list of slots the user has *edited* -- empty by default, so mask
    layers ask for that empty wrapper. A slot list of our own is not neutral: one
    all-panel white slot overrides the device-side colour program and the effect plays
    white (PartyHat), which is why none is vendored.
    """
    for effect in effects.values():
        assert effect.color_slots is bool(_mask_layers(effect)), effect.name


def test_effects_fit_in_one_request(effects: dict[str, FindPopEffect]) -> None:
    """Test every effect fits in the body size the device accepts.

    A ``/setD?`` body over 200 KiB is dropped and answered with ``200 OK``, so an
    effect that exceeds it would silently never animate. The layers of one effect share
    the body, which is why the total is what counts.
    """
    max_container = 153_216  # three quarters of 200 KiB, allowing for base64 + JSON
    for effect in effects.values():
        total = 3 * len(effect.layers)
        for layer in effect.layers:
            frame_bytes = 56 if isinstance(layer, MaskLayer) else PANEL_LEDS * 3
            total += len(layer.frames) * frame_bytes
        assert total <= max_container, effect.name


def test_effects_carry_their_app_pacing(effects: dict[str, FindPopEffect]) -> None:
    """Test each effect is played at the pace the app plays it.

    The hold is the container's third byte, ~23 ms per unit on the device, so it is
    what paces a replay. CountDown is the reference: the bundled asset is 108 frames at
    hold 2, a ~5 s loop, which is what the app shows.
    """
    for effect in effects.values():
        holds = {layer.frame_hold for layer in effect.layers}
        assert len(holds) == 1, effect.name  # layers of one effect share a pace
        assert 1 <= holds.pop() <= 0xFF, effect.name
    countdown = effects["CountDown"]
    assert len(countdown.layers) == 1
    assert len(countdown.layers[0].frames) == 108
    assert countdown.layers[0].frame_hold == 2


def test_effects_carry_one_colour_program_per_layer(
    effects: dict[str, FindPopEffect],
) -> None:
    """Test each layer gets the device-side program its colour comes from.

    ``c`` is the app's array with one program per layer: the masks give the shapes and
    the programs paint the colour (CountDown changes colour per number, PartyHat's cone
    is pink over an orange band). One program per layer is sent; a lone program travels
    as a bare string, the shape the colour path uses.
    """
    for effect in effects.values():
        assert len(effect.templates) == len(effect.layers), effect.name
        for program in effect.templates:
            assert program.startswith("bit"), effect.name
            assert base64.b64decode(program).startswith(b"\x6e\x2b"), effect.name
        if len(effect.layers) == 1:
            assert isinstance(effect.template, str), effect.name
        else:
            assert isinstance(effect.template, list), effect.name
    assert effects["CountDown"].template != effects["Ghost"].template


def test_an_rgb_only_stack_sends_no_colour_slots() -> None:
    """Test RGB24 layers carry their own colour and leave the ``e`` wrapper out."""
    layer = RgbLayer(frames=(bytes(PANEL_LEDS * 3),))
    effect = FindPopEffect(name="Rgb", layers=(layer,), templates=("bit",))
    assert effect.color_slots is False


def test_a_program_less_effect_falls_back_to_its_slot() -> None:
    """Test the optional cloud catalogue's shape: no program, one named colour.

    Cloud previews carry nothing in ``c``, so the library's flat template paints and
    the effect needs the slot list that names its colour -- the opposite of a bundled
    effect, which must not send one.
    """
    slot = [[[[0, [0, 1, 2]]], "#ff0000", 0]]
    layer = MaskLayer(frames=(frozenset({0}),))
    effect = FindPopEffect(name="Cloud", layers=(layer,), colors=slot)
    assert effect.template is None
    assert effect.slots == slot
    assert effect.color_slots is True


def test_rgb24_entries_still_load(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test an RGB24 layer loads too.

    The bundled library now ships a handful of RGB24 effects alongside the masks, and
    one of them mixes a mask layer with an RGB one, so both shapes have to load.
    """
    container = bytes([5, 1, 2]) + bytes(PANEL_LEDS * 3)
    entry = {
        "name": "Rgb",
        "layers": [
            {
                "kind": "rgb",
                "frame_hold": 2,
                "frames": base64.b85encode(zlib.compress(container)).decode("ascii"),
            }
        ],
        "templates": ["bit"],
    }
    path = tmp_path / "effects.json"  # type: ignore[operator]
    path.write_text(json.dumps({"effects": [entry]}), encoding="utf-8")
    monkeypatch.setattr(effects_module, "EFFECTS_PATH", path)
    load_effects.cache_clear()
    try:
        loaded = load_effects()
    finally:
        load_effects.cache_clear()
    layer = loaded[0].layers[0]
    assert isinstance(layer, RgbLayer)
    assert len(layer.frames[0]) == PANEL_LEDS * 3
