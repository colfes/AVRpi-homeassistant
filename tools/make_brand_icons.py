"""Draw the integration's brand icon (a generic AV receiver, no trademarks).

Run: python tools/make_brand_icons.py  (needs Pillow). Writes
custom_components/pioneer_avr/brand/icon.png (256 px) and icon@2x.png (512 px).
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent.parent / "custom_components" / "pioneer_avr" / "brand"


def draw(size: int) -> Image.Image:
    """Return the icon at ``size`` x ``size`` pixels."""
    s = size / 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    box = lambda x0, y0, x1, y1: [round(v * s) for v in (x0, y0, x1, y1)]  # noqa: E731
    # Chassis with feet
    d.rounded_rectangle(box(16, 64, 240, 184), radius=round(18 * s), fill="#263238")
    d.rectangle(box(36, 184, 64, 196), fill="#263238")
    d.rectangle(box(192, 184, 220, 196), fill="#263238")
    # Display with a level meter
    d.rounded_rectangle(box(36, 88, 150, 128), radius=round(6 * s), fill="#0b1a20")
    for i, h in enumerate((10, 18, 26, 20, 14, 22, 30, 16)):
        x = 46 + i * 12
        d.rectangle(box(x, 120 - h, x + 7, 120), fill="#4fc3f7")
    # Volume knob
    d.ellipse(box(166, 82, 222, 138), fill="#90a4ae")
    d.ellipse(box(174, 90, 214, 130), fill="#cfd8dc")
    d.line(box(194, 94, 194, 108), fill="#263238", width=round(5 * s))
    # Buttons
    for x in (40, 62, 84, 106, 128):
        d.ellipse(box(x, 148, x + 12, 160), fill="#78909c")
    return img


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    draw(256).save(OUT / "icon.png", optimize=True)
    draw(512).save(OUT / "icon@2x.png", optimize=True)
