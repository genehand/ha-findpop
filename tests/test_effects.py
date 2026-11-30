"""Test the bundled effect catalogue."""

import pytest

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
    """Test both frame kinds are present, by the name the app shows."""
    assert isinstance(effects["Ghost"], MaskEffect)
    assert isinstance(effects["Christmas"], RgbEffect)


def test_every_effect_has_frames(effects: dict[str, FindPopEffect]) -> None:
    """Test each effect carries frames the container header can address."""
    for effect in effects.values():
        assert 1 <= len(effect.frames) <= 0xFF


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
    enforces the same limit, repeats included; this keeps a hand-edit from slipping
    past it.
    """
    max_container = 153_216  # three quarters of 200 KiB, allowing for base64 + JSON
    for effect in effects.values():
        frame_bytes = 56 if isinstance(effect, MaskEffect) else PANEL_LEDS * 3
        sent = len(effect.frames) * effect.frame_repeat
        assert 3 + sent * frame_bytes <= max_container, effect.name


def test_frame_repeat_matches_the_apps_pacing(
    effects: dict[str, FindPopEffect],
) -> None:
    """Test frames are held twice, the app's ~90 ms, where the packet still fits.

    Repeats are real frames on the wire, so the two longest RGB24 effects keep one
    rather than exceed the body limit and silently never animate.
    """
    for effect in effects.values():
        assert effect.frame_repeat in (1, 2), effect.name
    assert effects["Ghost"].frame_repeat == 2
    assert effects["Christmas"].frame_repeat == 2
    assert effects["Duck"].frame_repeat == 1
    assert effects["Frog"].frame_repeat == 1
