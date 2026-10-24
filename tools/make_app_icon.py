#!/usr/bin/env python3
"""Draw the mobile app icon (mobile/assets/icon.png): a task card coming out of a printer.

    python3 tools/make_app_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
ICON_PATH = ROOT_DIR / "mobile" / "assets" / "icon.png"
SIZE = 1024
# Drawn at twice the size, then reduced: smooth edges without anti-aliasing primitives.
SCALE = 2

BACKGROUND = (10, 100, 216)  # the app's accent color
SLOT = (8, 44, 96)
PAPER = (255, 255, 255)
INK = (22, 22, 26)


def main() -> int:
    img = Image.new("RGB", (SIZE * SCALE, SIZE * SCALE), BACKGROUND)
    draw = ImageDraw.Draw(img)

    def box(x0: float, y0: float, x1: float, y1: float, **style: object) -> None:
        draw.rectangle([x0 * SCALE, y0 * SCALE, x1 * SCALE, y1 * SCALE], **style)

    left, right, top, bottom = 282, 742, 170, 860
    teeth = 10
    tooth = (right - left) / teeth
    torn = [(left + i * tooth / 2, bottom - (28 if i % 2 else 0)) for i in range(2 * teeth + 1)]
    outline = [(left, top), (right, top)] + list(reversed(torn))
    draw.polygon([(x * SCALE, y * SCALE) for x, y in outline], fill=PAPER)

    draw.rounded_rectangle([210 * SCALE, 112 * SCALE, 814 * SCALE, 196 * SCALE], radius=42 * SCALE, fill=SLOT)
    box(left - 10, 170, right + 10, 196, fill=SLOT)

    margin = 40
    box(372, 250, 652, 292, fill=INK)  # title
    box(left + margin, 330, right - margin, 340, fill=INK)  # rule
    box(left + margin, 382, 640, 400, fill=INK)  # description
    box(left + margin, 428, 580, 446, fill=INK)
    box(left + margin, 506, 420, 524, fill=INK)  # due date label and its line
    box(440, 516, right - margin, 524, fill=INK)
    box(left + margin, 578, right - margin, 780, outline=INK, width=10 * SCALE)  # notes box

    img.resize((SIZE, SIZE), Image.LANCZOS).save(ICON_PATH)
    print(f"wrote {ICON_PATH.relative_to(ROOT_DIR)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
