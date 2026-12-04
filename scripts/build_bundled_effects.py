"""Regenerate ``custom_components/findpop/effects.json`` from the app's own library.

The FINDPOP app ships a template library inside its JavaScript bundle, separate from
the downloadable cloud catalogue (`scripts/build_effects.py` covers that one). Those
bundled effects are what the app offers out of the box, and they are *frame
containers*: a 1-bit mask animation plus, for most of them, a device-side colour
program in ``param.c`` (``6e 2b 55 ...``) that animates the colour the plain
``COLOR_TEMPLATE`` (``6e 2b 51``) cannot.

Two things have to happen on the way in:

* **Geometry.** Effects are authored for 21x21, 30x30 or 40x40 panels. The app rescales
  them to the device; this script area-averages the square ones down to 21x21 so the
  CL441 lights the same picture. Non-square assets are skipped, because the panel is
  square and a stretched mask would draw the wrong shape.
* **The 255 frame ceiling.** A frame container counts its frames in one header byte.
  Effects over it are subsampled with a compensating hold, which keeps the vendor's
  duration: 108 frames at hold 2 and 54 at hold 4 both run ~5 s.

Usage::

    python3 scripts/build_bundled_effects.py            # ../findpop-rea/out.js
    python3 scripts/build_bundled_effects.py --bundle /path/to/out.js

This is the catalogue the integration **ships**: what the app offers out of the box.
The downloadable cloud set is separate and optional — see
``scripts/build_effects.py``, which writes a standalone file rather than this one.

``out.js`` is the Hermes bundle extracted from the vendor APK (gitignored in
``findpop-rea``, regenerated from the xapk). Only ``zlib``/``base64``/``json`` are
used, so it runs with the system Python and no venv.
"""

from __future__ import annotations

import argparse
import base64
from collections.abc import Iterable
import json
from pathlib import Path
import re
import zlib

DEFAULT_BUNDLE = Path(__file__).resolve().parent.parent.parent / "findpop-rea" / "out.js"
OUT_PATH = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "findpop"
    / "effects.json"
)

#: The panel every vendored effect is drawn for.
PANEL_WIDTH = PANEL_HEIGHT = 21
PANEL_LEDS = PANEL_WIDTH * PANEL_HEIGHT
MASK_FRAME_BYTES = (PANEL_LEDS + 7) // 8

#: Frame container types this script can read: 1 = 1-bit masks, 5 = RGB24.
FRAME_TYPE_MASK = 1
FRAME_TYPE_RGB = 5
#: Header byte of the app's ``myCompress`` wrapper (``[0, len>>16, len>>8, len]``).
COMPRESSED_PREFIX = 0

#: A frame container stores its count in one byte, so this is the ceiling.
MAX_FRAMES = 0xFF
#: Source geometries that are square, and therefore safe to resample to 21x21.
SQUARE_PANELS = {21: 21, 30: 30, 40: 40}

BLOCK_RE = re.compile(
    r"r\d+ = \{'id': '(?P<id>[^']+)', 'name': '(?P<name>[^']*)', "
    r"'source': null, 'type': '(?P<type>[^']*)'\};"
)
ARRAY_RE = re.compile(r"^\s*(?P<reg>r\d+) = (?P<list>\[.*\]);$")
ASSIGN_RE = re.compile(r"^\s*(?P<reg>r\d+)\['(?P<key>[a-z]+)'\] = (?P<src>r\d+);$")
REQUIREMENTS_RE = re.compile(
    r"^\s*(?P<reg>r\d+) = \{'model': '(?P<model>[^']*)', 'width': (?P<width>\d+), "
    r"'height': (?P<height>\d+), 'depth': (?P<depth>\d+)\};$"
)
STRING_RE = re.compile(r"'((?:[^'\\]|\\.)*)'")
SLOT_RE = re.compile(r"'sourceString': '(\[\[.*?\])'")

#: JS string escapes that can appear inside a bundle literal.
_ESCAPES = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "0": "\0",
    "\\": "\\",
    "'": "'",
    '"': '"',
}
_ESCAPE_RE = re.compile(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", re.DOTALL)


def _unescape(literal: str) -> str:
    r"""Decode the JS string escapes in a literal taken out of the bundle.

    It matters for the base64 payloads: the vendor's own tooling wraps some of them
    with an escaped ``\\n`` in the middle of the string. A base64 decoder discards a
    real newline but not the escape's ``n``, which is a valid base64 character, so the
    literal decodes to garbage and the container looks corrupt (Wreath, Lollipop and
    WitchHat each lost their first ``param.a`` this way).
    """

    def replace(match: re.Match[str]) -> str:
        token = match.group(1)
        if token[0] == "x" and len(token) == 3:
            return chr(int(token[1:], 16))
        if token[0] == "u" and len(token) == 5:
            return chr(int(token[1:], 16))
        return _ESCAPES.get(token, token)

    return _ESCAPE_RE.sub(replace, literal)


def _strings(literal: str) -> list[str]:
    """Return the string literals of a JS array literal, in order."""
    return [_unescape(value) for value in STRING_RE.findall(literal) if value != "null"]


def _blocks(lines: list[str]) -> Iterable[dict[str, object]]:
    """Yield every effect literal in the bundle with its ``param`` and geometry."""
    for index, line in enumerate(lines):
        block = BLOCK_RE.search(line)
        if block is None:
            continue
        arrays: dict[str, str] = {}
        assigned: dict[str, str] = {}
        geometry: dict[str, int] | None = None
        slots: list[object] | None = None
        for follow in lines[index + 1 : index + 120]:
            array = ARRAY_RE.match(follow)
            if array is not None:
                arrays[array.group("reg")] = array.group("list")
                continue
            assign = ASSIGN_RE.match(follow)
            if assign is not None and assign.group("key") == "requirements":
                break
            if assign is not None:
                literal = arrays.get(assign.group("src"))
                if literal is not None:
                    assigned[assign.group("key")] = literal
                found = SLOT_RE.search(follow)
                if found is not None and slots is None:
                    slots = json.loads(found.group(1))
                continue
            requirements = REQUIREMENTS_RE.match(follow)
            if requirements is not None and geometry is None:
                geometry = {
                    "width": int(requirements.group("width")),
                    "height": int(requirements.group("height")),
                }
        param = {key: _strings(literal) for key, literal in assigned.items()}
        yield {
            "id": block.group("id"),
            "name": block.group("name"),
            "geometry": geometry,
            "param": param,
            "colors": slots,
        }


def _container(blob: str) -> bytes | None:
    """Return a frame container from a ``param.a`` entry, unwrapping ``myCompress``."""
    try:
        raw = base64.b64decode(blob)
    except (ValueError, TypeError):
        return None
    if not raw:
        return None
    if raw[0] == COMPRESSED_PREFIX:
        try:
            return zlib.decompress(raw[4:])
        except zlib.error:
            return None
    if raw[0] in (FRAME_TYPE_MASK, FRAME_TYPE_RGB):
        return raw
    return None


def _rgb_frames(container: bytes, width: int, height: int) -> list[bytes]:
    """Split a type 5 container into its RGB24 frames."""
    size = width * height * 3
    return [
        container[3 + index * size : 3 + (index + 1) * size]
        for index in range(container[1])
    ]


def _entry(
    block: dict[str, object],
    param: dict[str, list[str]],
    seen: dict[str, int],
    layers: list[dict[str, object]],
) -> dict[str, object] | None:
    """Return one ``effects.json`` entry, named uniquely, or ``None`` if unusable.

    ``param.a`` is a **stack of layers** and ``param.c`` one colour program per layer;
    the app sends both as arrays and the device draws them together. Wreath is the
    small case that proves it: its first container is the ring and its second the red
    bow, and a packet carrying only the first paints a ring with no bow.

    The programs are cut to one per layer. 56 bundle entries carry an extra program
    with nothing to draw it (the app keeps alternatives there); sending one more block
    than there are layers is untested on hardware, so it stays out.
    """
    templates = list(param.get("c") or [])
    if len(templates) < len(layers):
        return None
    name = str(block["name"])
    seen[name] = seen.get(name, 0) + 1
    if seen[name] > 1:
        name = f"{name} {seen[name]}"
    return {
        "name": name,
        "layers": layers,
        "templates": templates[: len(layers)],
    }


def _mask_frames(container: bytes, width: int, height: int) -> list[set[int]]:
    """Unpack a type 1 container into the LED indices lit in each frame."""
    stride = (width * height + 7) // 8
    frames = int.from_bytes(bytes([container[1]]), "big")
    return [
        {
            led
            for led in range(width * height)
            if container[3 + index * stride + led // 8] >> (led % 8) & 1
        }
        for index in range(frames)
    ]


def _downscale(frames: list[set[int]], width: int, height: int) -> list[set[int]]:
    """Area-average a mask animation onto the 21x21 panel.

    The app lets its native layer rescale the asset; a plain box filter is the closest
    thing to it here. A destination LED is lit when at least half of the source cells
    under it are, which keeps thin strokes (a digit's stem) from disappearing.
    """
    if (width, height) == (PANEL_WIDTH, PANEL_HEIGHT):
        return frames
    scaled: list[set[int]] = []
    for frame in frames:
        lit: set[int] = set()
        for dy in range(PANEL_HEIGHT):
            y0 = dy * height // PANEL_HEIGHT
            y1 = max(y0 + 1, (dy + 1) * height // PANEL_HEIGHT)
            for dx in range(PANEL_WIDTH):
                x0 = dx * width // PANEL_WIDTH
                x1 = max(x0 + 1, (dx + 1) * width // PANEL_WIDTH)
                cells = (y1 - y0) * (x1 - x0)
                on = sum(1 for sy in range(y0, y1) for sx in range(x0, x1)
                         if sy * width + sx in frame)
                if on * 2 >= cells:
                    lit.add(dy * PANEL_WIDTH + dx)
        scaled.append(lit)
    return scaled


def _bits(frame: set[int]) -> bytes:
    """Pack one frame's LED indices into a plane, least-significant bit first."""
    plane = bytearray(MASK_FRAME_BYTES)
    for led in frame:
        plane[led // 8] |= 0x01 << (led % 8)
    return bytes(plane)


def _pack(frames: list[set[int]], hold: int) -> bytes:
    """Pack mask frames into a type 1 container for the 21x21 panel."""
    planes = [_bits(frame) for frame in frames]
    return bytes((FRAME_TYPE_MASK, len(planes), hold)) + b"".join(planes)


def _collapse(frames: list[set[int]]) -> list[set[int]]:
    """Reduce a still animation to one frame.

    Most bundled assets are stills: the same tree silhouette 27 times, with the
    animation coming from the colour program rather than the frames. A single frame is
    all the device needs to run that program.

    Duplicates in an *animated* asset stay, deliberately: CountDown repeats a digit
    across frames to hold it, so dropping them would play it too fast.
    """
    if len({frozenset(frame) for frame in frames}) == 1:
        return frames[:1]
    return frames


def _fit(frames: list[set[int]], hold: int) -> tuple[list[set[int]], int]:
    """Subsample to the header's frame ceiling, keeping the vendor's duration."""
    step = -(-len(frames) // MAX_FRAMES)  # ceil
    if step == 1:
        return frames, hold
    kept = frames[::step]
    scaled = hold * step
    if not 1 <= scaled <= 0xFF:
        raise ValueError(f"{len(frames)} frames at hold {hold} need hold {scaled}")
    return kept, scaled


def _layer(kind: str, hold: int, frames: list[object]) -> dict[str, object]:
    """Return one layer record: its type, pacing byte and packed frames."""
    header = FRAME_TYPE_RGB if kind == "rgb" else FRAME_TYPE_MASK
    packed = bytes((header, len(frames), hold)) + b"".join(frames)  # type: ignore[arg-type]
    return {
        "kind": kind,
        "frame_hold": hold,
        "frames": base64.b85encode(zlib.compress(packed, 9)).decode("ascii"),
    }


def _mask_layer(container: bytes, width: int, height: int) -> dict[str, object] | None:
    """Turn a type 1 container into a vendored mask layer."""
    frames = _mask_frames(container, width, height)
    if not frames:
        return None
    frames = _collapse(_downscale(frames, width, height))
    if not any(frames):
        return None
    try:
        frames, hold = _fit(frames, container[2])
    except ValueError:
        return None
    planes = [_bits(frame) for frame in frames]
    return _layer("mask", hold, planes)


def _rgb_layer(container: bytes, width: int, height: int) -> dict[str, object] | None:
    """Turn a type 5 container into a vendored RGB24 layer."""
    frames = _rgb_frames(container, width, height)
    if not frames or (width, height) != (PANEL_WIDTH, PANEL_HEIGHT):
        return None
    if len(set(frames)) == 1:
        frames = frames[:1]
    keep = -(-len(frames) // MAX_FRAMES)
    frames = frames[::keep]
    hold = container[2] * keep
    if not 1 <= hold <= 0xFF:
        return None
    return _layer("rgb", hold, list(frames))


def build(lines: list[str]) -> list[dict[str, object]]:
    """Turn the bundle into the effects ``effects.json`` carries."""
    effects: list[dict[str, object]] = []
    seen: dict[str, int] = {}
    for block in _blocks(lines):
        geometry = block["geometry"]
        param = block["param"]
        if not isinstance(geometry, dict) or not isinstance(param, dict):
            continue
        width, height = geometry["width"], geometry["height"]
        if width != height or width not in SQUARE_PANELS:
            continue
        layers: list[dict[str, object]] = []
        for container in (_container(blob) for blob in param.get("a") or []):
            if container is None:
                continue
            if container[0] == FRAME_TYPE_MASK:
                layer = _mask_layer(container, width, height)
            elif container[0] == FRAME_TYPE_RGB:
                layer = _rgb_layer(container, width, height)
            else:
                layer = None
            if layer is None:
                # A stack with a hole would draw the wrong picture, so the whole
                # effect is dropped rather than vendored half-complete.
                layers = []
                break
            layers.append(layer)
        if not layers:
            continue
        entry = _entry(block, param, seen, layers)
        if entry is not None:
            effects.append(entry)
    effects.sort(key=lambda effect: str(effect["name"]).casefold())
    return effects


def main() -> None:
    """Read the bundle and write ``effects.json``."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()

    lines = args.bundle.read_text(encoding="utf-8", errors="replace").split("\n")
    effects = build(lines)
    payload = {
        "panel": {"width": PANEL_WIDTH, "height": PANEL_HEIGHT},
        "source": "bundled",
        "effects": effects,
    }
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(  # noqa: T201
        f"Wrote {len(effects)} effects, {args.out.stat().st_size} bytes, to {args.out}"
    )


if __name__ == "__main__":
    main()
