"""Download the vendor's *cloud* effect catalogue into a standalone JSON file.

This is the **optional** half of the effects story. The catalogue the integration
ships is the app's built-in library, which those effects are not: the cloud set is
what the app only offers after you download an effect, and its previews are thumbnails
(44 frames where the app plays 368).

Two things make it a second-class citizen here:

* the previews are not what the app plays, so a replay is close but not identical;
* four catalogue entries carry no frame container at all (their payload is the
  undecoded ``param.dl``), so they are skipped.

Usage::

    python scripts/build_effects.py [--catalogue URL] [--out PATH]

The default output is ``scripts/downloaded_effects.json`` — a fixture, not something
the integration loads. Point ``--out`` at
``custom_components/findpop/effects.json`` to swap the shipped catalogue over.

Only ``zlib``/``base64``/``json``/``urllib`` are used, so it runs with the system
Python and no venv. Re-run it only when the vendor bumps the catalogue; the output is
stably sorted, so a rerun that changes nothing produces an identical file.
"""

from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass
import json
from pathlib import Path
import urllib.request
import zlib

CATALOGUE_URL = "https://cloud2.findpop.net/source.json"
#: The vendor's CDN answers 403 to urllib's default agent, so identify as a plain client.
USER_AGENT = "Mozilla/5.0 (compatible; ha-findpop build_effects)"
#: Where this script writes by default. It is deliberately *not* the shipped
#: catalogue: the integration vendors the app's **bundled** library
#: (``scripts/build_bundled_effects.py``) and the downloadable cloud set is a separate,
#: smaller one. Pass ``--out custom_components/findpop/effects.json`` to replace the
#: shipped file with this one on purpose.
OUT_PATH = Path(__file__).resolve().parent / "downloaded_effects.json"

#: The panel the vendored effects fit, in LEDs per row and column.
PANEL_WIDTH = 21
PANEL_HEIGHT = 21
PANEL_LEDS = PANEL_WIDTH * PANEL_HEIGHT

#: Frame container types we can send: 1 is a 1-bit mask plane, 5 is an RGB24 plane.
KIND_MASK = 1
KIND_RGB = 5
#: Bytes per frame for each container type, from the container header.
FRAME_BYTES = {KIND_MASK: (PANEL_LEDS + 7) // 8, KIND_RGB: PANEL_LEDS * 3}

#: The device drops any ``POST /kbd`` body larger than this and answers 200 anyway, so
#: the animation silently never renders. Measured on fw 2.1.13: 115 RGB24 frames
#: (203 233 B of body) render, 116 (204 997 B) do not. The body is the base64 of the
#: container inside a JSON packet, so it is about 4/3 of the container plus a header.
MAX_BODY_BYTES = 204_800
BODY_OVERHEAD_BYTES = 512

#: Types 1 and 5 store the frame count in a single header byte, so a container cannot
#: describe more than 255 frames; the library refuses to build one that claims more.
MAX_FRAMES = 0xFF

#: Frames are paced by the container's third byte, the vendor's own frame hold (roughly
#: 23 ms per unit), so the catalogue's value is vendored verbatim and nothing is
#: repeated on the wire. The field stays in ``effects.json`` so a future effect can be
#: stretched without regenerating the containers.
FRAME_REPEAT = 1

#: Hold overrides, for effects the app does not play at the rate the asset asks for.
#:
#: The vendor authors a hold per effect (2 for most, 4 for CountDown) and the catalogue
#: carries it, but the app does not always send that byte: Christmas plays at about
#: twice the vendored rate on the strip, i.e. the app hands the device a hold of 4.
#: A/B'd on the CL441 (fw 2.1.13) against the app: hold 2 is ~2.4 s per 44-frame loop,
#: hold 4 is ~4.1 s and matches. Keys are the catalogue's own effect names. Check any
#: other suspect effect the same way (``../findpop-rea/rgb_timing_probe.py <name> 2|4``)
#: rather than guessing here.
APP_FRAME_HOLDS: dict[str, int] = {"Christmas": 4}
KIND_NAME = {KIND_MASK: "mask", KIND_RGB: "rgb"}
#: First bytes that mark a base64 payload as a container, not a compressed body:
#: 1 = masks, 3 = graffiti canvas, 5 = RGB24.
RAW_CONTAINER_TYPES = (1, 3, 5)


@dataclass(frozen=True)
class Effect:
    """One catalogue entry, ready to write out."""

    name: str
    kind: str
    colors: list[object] | None
    container: bytes
    frame_repeat: int
    frame_hold: int


def _decode_container(blob: str) -> bytes | None:
    """Return a frame container, unwrapping the catalogue's optional compression.

    The catalogue mixes both spellings: some ``param.a`` entries are the container
    itself in base64, others are ``base64(uint32 BE length || zlib(container))``.
    Anything else (a bundled asset that is not a frame stream) returns ``None``.
    """
    raw = base64.b64decode(blob)
    if raw and raw[0] in RAW_CONTAINER_TYPES:
        return raw
    try:
        return zlib.decompress(raw[4:])
    except zlib.error:
        return None


def _body_bytes(kind: int, frames: int) -> int:
    """Return roughly the ``/setD?`` body size an effect costs on the wire."""
    container = 3 + frames * FRAME_REPEAT * FRAME_BYTES[kind]
    return (container + 2) // 3 * 4 + BODY_OVERHEAD_BYTES


def _colors(entry: dict[str, object]) -> list[object] | None:
    """Return the colour slot list of a mask effect, if the catalogue has one.

    ``diyParam.c`` holds one entry per plane of the effect and each ``sourceString`` is
    a complete slot list, in the shape the effect packet's ``e.c`` takes. Effects are
    vendored one plane at a time, so the first entry is the one that applies.
    """
    diy = entry.get("diyParam")
    if not isinstance(diy, dict):
        return None
    slots = diy.get("c")
    if not isinstance(slots, list) or not slots:
        return None
    return json.loads(str(slots[0]["sourceString"]))


def _effect(entry: dict[str, object]) -> Effect | None:
    """Return the effect a catalogue entry describes, or ``None`` if it is unusable.

    An effect needs exactly one frame container of a type the library sends, sized for
    a 21x21 panel and small enough that the device accepts the packet. Multi-plane
    entries are skipped: the device renders one plane container per effect, and
    stacking several in one packet has not been verified.
    """
    requirements = entry.get("requirements")
    if not isinstance(requirements, dict):
        return None
    if (requirements.get("width"), requirements.get("height")) != (
        PANEL_WIDTH,
        PANEL_HEIGHT,
    ):
        return None
    param = entry.get("param")
    if not isinstance(param, dict):
        return None
    blobs = param.get("a")
    if not isinstance(blobs, list) or len(blobs) != 1 or not isinstance(blobs[0], str):
        return None

    container = _decode_container(blobs[0])
    if container is None or len(container) < 3:
        return None
    kind = container[0]
    frames = container[1]
    if kind not in FRAME_BYTES or not 1 <= frames <= MAX_FRAMES:
        return None
    if len(container) != 3 + frames * FRAME_BYTES[kind]:
        return None
    if _body_bytes(kind, frames) > MAX_BODY_BYTES:
        return None
    name = str(entry["name"])
    return Effect(
        name=name,
        kind=KIND_NAME[kind],
        colors=_colors(entry) if kind == KIND_MASK else None,
        container=container,
        frame_repeat=FRAME_REPEAT,
        frame_hold=APP_FRAME_HOLDS.get(name, container[2]),
    )


def _unique(effects: list[Effect]) -> list[Effect]:
    """Rename duplicates (the catalogue has two different "Ghost" effects)."""
    seen: dict[str, int] = {}
    unique: list[Effect] = []
    for effect in effects:
        seen[effect.name] = seen.get(effect.name, 0) + 1
        name = effect.name
        if seen[name] > 1:
            name = f"{name} {seen[effect.name]}"
        unique.append(
            Effect(
                name,
                effect.kind,
                effect.colors,
                effect.container,
                effect.frame_repeat,
                effect.frame_hold,
            )
        )
    return unique


def build(catalogue: list[dict[str, object]]) -> dict[str, object]:
    """Turn the vendor catalogue into the file the integration ships."""
    effects = [effect for entry in catalogue if (effect := _effect(entry)) is not None]
    effects.sort(key=lambda effect: effect.name.casefold())
    return {
        "panel": {"width": PANEL_WIDTH, "height": PANEL_HEIGHT},
        "effects": [
            {
                "name": effect.name,
                "kind": effect.kind,
                "colors": effect.colors,
                "template": None,  # cloud previews carry no colour program
                "frame_repeat": effect.frame_repeat,
                "frame_hold": effect.frame_hold,
                "frames": base64.b85encode(zlib.compress(effect.container, 9)).decode(
                    "ascii"
                ),
            }
            for effect in _unique(effects)
        ],
    }


def _load(source: str) -> list[dict[str, object]]:
    """Read the catalogue from a URL, or from a saved copy for an offline rerun."""
    if source.startswith(("http://", "https://")):
        request = urllib.request.Request(  # noqa: S310
            source, headers={"User-Agent": USER_AGENT}
        )
        with urllib.request.urlopen(request, timeout=60) as reply:  # noqa: S310
            return json.load(reply)
    return json.loads(Path(source).read_text(encoding="utf-8"))


def main() -> None:
    """Fetch the catalogue and write ``effects.json``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", default=CATALOGUE_URL)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()

    payload = build(_load(args.catalogue))
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(  # noqa: T201
        f"Wrote {len(payload['effects'])} effects, "
        f"{args.out.stat().st_size} bytes, to {args.out}"
    )


if __name__ == "__main__":
    main()
