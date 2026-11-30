#!/usr/bin/env python3
"""Generate the brand images of the integration.

Home Assistant shows ``brand/icon.png`` (square, 256x256) where space is tight and
``brand/logo.png`` (landscape, shortest side 128-256) where there is room, both for
light and dark themes, so the images use a transparent background.

    uv run --with pillow scripts/brand_images.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

BRAND_DIR = Path(__file__).resolve().parent.parent / "custom_components/findpop/brand"

#: The strand colors, cool on the left and warm on the right.
START = (56, 189, 248)
END = (244, 114, 182)
#: The number of pixels the strands touch the edges, so the mark is trimmed.
INSET = 8


def _mix(start: tuple[int, int, int], end: tuple[int, int, int], ratio: float):
    return tuple(round(a + (b - a) * ratio) for a, b in zip(start, end, strict=True))


def _draw_curtain(
    size: tuple[int, int], strands: int, dots: int, dot: int
) -> Image.Image:
    """Draw a curtain of lit strands on a transparent background."""
    width, height = size
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    spacing = (width - 2 * INSET) / (strands - 1)
    for column in range(strands):
        x = INSET + column * spacing
        color = _mix(START, END, column / (strands - 1))
        for row in range(dots):
            y = INSET + row * (height - 2 * INSET) / (dots - 1)
            draw.ellipse(
                (x - dot, y - dot, x + dot, y + dot),
                fill=(*color, 255),
            )

    return image


def main() -> None:
    """Write icon.png and logo.png."""
    BRAND_DIR.mkdir(parents=True, exist_ok=True)

    icon = _draw_curtain((256, 256), strands=5, dots=9, dot=9)
    icon.save(BRAND_DIR / "icon.png", optimize=True)

    logo = _draw_curtain((256, 128), strands=9, dots=6, dot=7)
    logo.save(BRAND_DIR / "logo.png", optimize=True)

    print(f"Wrote {BRAND_DIR / 'icon.png'} and {BRAND_DIR / 'logo.png'}")


if __name__ == "__main__":
    main()
