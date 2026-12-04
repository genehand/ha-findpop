"""Light platform for the FindPop integration."""

import logging
from typing import Any, override

from aiofindpop import FindPopDevice
from aiofindpop.commands import mask_container, mask_plane, rgb_container

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import FindPopConfigEntry, FindPopCoordinator
from .effects import PANEL_LEDS, FindPopEffect, MaskLayer, load_effects
from .entity import FindPopEntity

_LOGGER = logging.getLogger(__name__)

# The device serializes commands behind one connection, so one update at a time.
PARALLEL_UPDATES = 1


def _brightness_to_device(brightness: int) -> int:
    """Scale a 0-255 Home Assistant brightness to the device's 0-100 range."""
    return max(1, round(brightness * 100 / 255))


def _brightness_from_device(brightness: int) -> int:
    """Scale the device's 0-100 brightness to the 0-255 Home Assistant range."""
    return round(brightness * 255 / 100)


def _rgb_from_hex(hex_color: str | None) -> tuple[int, int, int] | None:
    """Convert the device's ``#rrggbb`` color into an RGB tuple.

    The device reports no color while it plays an effect or an image.
    """
    if hex_color is None:
        return None
    digits = hex_color.removeprefix("#")
    if len(digits) != 6:
        return None
    try:
        return (
            int(digits[0:2], 16),
            int(digits[2:4], 16),
            int(digits[4:6], 16),
        )
    except ValueError:
        return None


def _hex_from_rgb(rgb: tuple[int, int, int]) -> str:
    """Convert an RGB tuple into the ``#rrggbb`` color the device expects."""
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FindPopConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the FindPop light."""
    coordinator = entry.runtime_data
    effects: tuple[FindPopEffect, ...] = ()
    # The bundled effects are drawn for a 21x21 panel. On any other geometry their
    # masks would light the wrong LEDs, so the light offers no effects at all.
    if coordinator.data.led_count == PANEL_LEDS:
        effects = await hass.async_add_executor_job(load_effects)
    async_add_entities([FindPopLight(coordinator, effects)])


class FindPopLight(FindPopEntity, LightEntity):
    """A FindPop curtain light.

    The device renders two kinds of thing: a single colour from a template, and frame
    streams it calls effects. It reports neither which effect is playing nor even
    reliably that frames are: a mask effect leaves the slot colour in ``hexColor``, an
    RGB one leaves it empty. So the playing effect is tracked here, optimistically.
    """

    _attr_name = None
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(
        self, coordinator: FindPopCoordinator, effects: tuple[FindPopEffect, ...]
    ) -> None:
        """Initialize the light."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_light"
        self._effects = {effect.name: effect for effect in effects}
        self._attr_effect_list = list(self._effects) or None
        if self._attr_effect_list:
            self._attr_supported_features = LightEntityFeature.EFFECT
        self._attr_effect: str | None = None

    @property
    def _device(self) -> FindPopDevice:
        """Return the client that talks to the device."""
        return self.coordinator.client

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether the strip is lit.

        The raw ``power`` field is inverted, so this uses the library's
        interpretation rather than the field itself.
        """
        return self.coordinator.data.is_on

    @property
    @override
    def brightness(self) -> int | None:
        """Return the brightness between 0 and 255."""
        brightness = self.coordinator.data.brightness
        return None if brightness is None else _brightness_from_device(brightness)

    @property
    @override
    def rgb_color(self) -> tuple[int, int, int] | None:
        """Return the last color the device was given."""
        return _rgb_from_hex(self.coordinator.data.hex_color)

    async def _async_leave_image_mode(self) -> None:
        """Cancel a running effect, which otherwise swallows color commands."""
        if self._attr_effect is None and self.coordinator.data.hex_color is not None:
            return
        await self._device.async_cancel_effect()
        self._attr_effect = None

    async def _async_apply_effect(self, effect: FindPopEffect) -> None:
        """Push an effect's layers to the device in one packet.

        Each layer becomes its own frame container, in drawing order, and the packet
        carries the effect's colour programs (``c``) with an empty slot list so the
        device runs them. Sending one layer of a stack is not a partial effect:
        Wreath would be a ring with no bow. The pacing byte lives inside its layer's
        container, which is why containers are built here rather than in the model.
        """
        containers = [
            mask_container(
                [mask_plane(frame, led_count=PANEL_LEDS) for frame in layer.frames],
                frame_hold=layer.frame_hold,
            )
            if isinstance(layer, MaskLayer)
            else rgb_container(layer.frames, frame_hold=layer.frame_hold)
            for layer in effect.layers
        ]
        await self._device.async_set_layers(
            containers,
            colors=effect.slots if effect.color_slots else None,
            template=effect.template,
            color_slots=effect.color_slots,
        )

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on, applying color, effect and brightness when given."""
        effect: FindPopEffect | None = None
        if ATTR_EFFECT in kwargs:
            effect = self._effects.get(kwargs[ATTR_EFFECT])
            if effect is None:
                _LOGGER.warning("Unknown FindPop effect: %s", kwargs[ATTR_EFFECT])

        if ATTR_RGB_COLOR in kwargs or effect is not None:
            await self._async_leave_image_mode()

        if ATTR_RGB_COLOR in kwargs:
            await self._device.async_set_color(_hex_from_rgb(kwargs[ATTR_RGB_COLOR]))

        if effect is not None:
            # A frame command lights the strip itself, so no explicit power command is
            # needed. Brightness still applies: the device dims a frame effect.
            await self._async_apply_effect(effect)
            self._attr_effect = effect.name

        if ATTR_BRIGHTNESS in kwargs:
            await self._device.async_set_brightness(
                _brightness_to_device(kwargs[ATTR_BRIGHTNESS])
            )

        if effect is None and not self.is_on:
            await self._device.async_turn_on()

        await self.coordinator.async_refresh()

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off, stopping a running effect first."""
        # Power alone leaves the device in image mode, and the frames would resume on
        # the next turn-on, so the effect is cancelled rather than paused.
        if self._attr_effect is not None:
            await self._async_leave_image_mode()
        await self._device.async_turn_off()
        await self.coordinator.async_refresh()
