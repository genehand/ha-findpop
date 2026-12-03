"""Test the bundled effect catalogue."""

import base64
import json
import zlib

import pytest

from custom_components.findpop import effects as effects_module
from custom_components.findpop.effects import (
    PANEL_LEDS,
    FindPopEffect,
    MaskEffect,
    RgbEffect,
    load_effects,
)


@pytest.fixture(scope="module")
def effects() -> dict[str, FindPopEffect]:
    """Return the bundled effects by name."""
    return {effect.name: effect for effect in load_effects()}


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
    assert isinstance(effects["Ghost"], MaskEffect)
    assert isinstance(effects["Christmas"], MaskEffect)
    assert isinstance(effects["CountDown"], MaskEffect)


def test_every_effect_has_frames(effects: dict[str, FindPopEffect]) -> None:
    """Test each effect carries frames the container header can address.

    Types 1 and 5 keep the count in one header byte, so 255 is the ceiling: an effect
    over it is refused by the library when it is selected, not merely slow.
    """
    for effect in effects.values():
        assert 1 <= len(effect.frames) <= 0xFF, effect.name
        assert 1 <= effect.frame_hold <= 0xFF, effect.name


def test_frames_fit_the_panel(effects: dict[str, FindPopEffect]) -> None:
    """Test no frame addresses an LED the curtain does not have."""
    for effect in effects.values():
        if isinstance(effect, MaskEffect):
            assert all(isinstance(frame, frozenset) for frame in effect.frames), (
                effect.name
            )
            assert all(
                0 <= led < PANEL_LEDS for frame in effect.frames for led in frame
            ), effect.name
        else:
            assert all(len(frame) == PANEL_LEDS * 3 for frame in effect.frames), (
                effect.name
            )


def test_mask_colours_are_colour_slots(effects: dict[str, FindPopEffect]) -> None:
    """Test mask effects carry the app's slot list in the packet's ``e.c`` shape."""
    for effect in effects.values():
        if not isinstance(effect, MaskEffect) or effect.colors is None:
            continue
        assert len(effect.colors) >= 1, effect.name
        for slot in effect.colors:
            region, colour, flag = slot
            assert colour.startswith("#"), effect.name
            assert len(colour) == 7, effect.name
            assert flag in (0, 1), effect.name
            assert isinstance(region[0][0], int), effect.name


def test_effects_fit_in_one_request(effects: dict[str, FindPopEffect]) -> None:
    """Test every effect fits in the body size the device accepts.

    A ``/setD?`` body over 200 KiB is dropped and answered with ``200 OK``, so an
    effect that exceeds it would silently never animate. ``scripts/build_effects.py``
    enforces the same limit; this keeps a hand-edit from slipping past it.
    """
    max_container = 153_216  # three quarters of 200 KiB, allowing for base64 + JSON
    for effect in effects.values():
        frame_bytes = 56 if isinstance(effect, MaskEffect) else PANEL_LEDS * 3
        sent = len(effect.frames) * effect.frame_repeat
        assert 3 + sent * frame_bytes <= max_container, effect.name


def test_effects_carry_their_app_pacing(effects: dict[str, FindPopEffect]) -> None:
    """Test each effect is played at the pace the app plays it.

    The hold is the container's third byte, ~23 ms per unit on the device, so it is
    what paces a replay; repeating frames instead would spend the 255-frame budget and
    the 200 KiB body, so nothing is repeated. CountDown is the reference: the bundled
    asset is 108 frames at hold 2, a ~5 s loop, which is what the app shows.
    """
    for effect in effects.values():
        assert 1 <= effect.frame_hold <= 0xFF, effect.name
        assert effect.frame_repeat == 1, effect.name
    assert len(effects["CountDown"].frames) == 108
    assert effects["CountDown"].frame_hold == 2


def test_effects_carry_their_colour_program(effects: dict[str, FindPopEffect]) -> None:
    """Test each effect ships the device-side template its colour comes from.

    The bundled effects pair mask frames with a ``6e 2b 55`` program: the masks give
    the shapes, the template animates the colour (CountDown changes colour per
    number). Without it every effect would paint one flat slot colour.
    """
    for effect in effects.values():
        assert effect.template is not None, effect.name
        assert effect.template.startswith("bit"), effect.name
    assert effects["CountDown"].template != effects["Ghost"].template


def test_rgb24_entries_still_load(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test an RGB24 entry loads too, even though the bundled library has none.

    The downloadable cloud catalogue ships RGB24 effects alongside masks, so the
    loader keeps both shapes.
    """
    container = bytes([5, 1, 2]) + bytes(PANEL_LEDS * 3)
    entry = {
        "name": "Rgb",
        "kind": "rgb",
        "colors": None,
        "template": None,
        "frame_hold": 2,
        "frame_repeat": 1,
        "frames": base64.b85encode(zlib.compress(container)).decode("ascii"),
    }
    path = tmp_path / "effects.json"  # type: ignore[operator]
    path.write_text(json.dumps({"effects": [entry]}), encoding="utf-8")
    monkeypatch.setattr(effects_module, "EFFECTS_PATH", path)
    load_effects.cache_clear()
    try:
        loaded = load_effects()
    finally:
        load_effects.cache_clear()
    assert isinstance(loaded[0], RgbEffect)
    assert len(loaded[0].frames[0]) == PANEL_LEDS * 3
