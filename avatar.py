#!/usr/bin/env python3
"""Draw avatar.png for Ombak Konsentrasi Crypto (512x512, Pillow).

A deep-sea disc, three rising wave crests for the three concentrated
names, and one bright crest dot for the profit lock. Deterministic:
same input, same pixels, no fonts and no network.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 512
OUT = Path(__file__).resolve().parent / "avatar.png"

SEA = (7, 32, 54)
DEEP = (10, 58, 92)
CRESTS = [(24, 132, 176), (38, 186, 214), (110, 231, 240)]
FOAM = (236, 253, 255)
LOCK = (255, 196, 64)


def wave_points(base_y: float, amp: float, phase: float,
                lift: float) -> list[tuple[float, float]]:
    points = []
    for x in range(0, SIZE + 1, 4):
        t = x / SIZE
        y = base_y - lift * t + amp * math.sin(phase + t * math.pi * 2.6)
        points.append((float(x), y))
    return points


def main() -> int:
    img = Image.new("RGB", (SIZE, SIZE), SEA)
    draw = ImageDraw.Draw(img, "RGBA")
    # Concentric depth rings behind the waves.
    for radius, alpha in ((238, 46), (196, 38), (154, 30)):
        draw.ellipse([SIZE / 2 - radius, SIZE / 2 - radius,
                      SIZE / 2 + radius, SIZE / 2 + radius],
                     fill=DEEP + (alpha,))
    # Three filled wave bands, darkest at the back.
    bands = [(372, 26, 0.4, 70), (330, 30, 1.7, 96), (286, 34, 3.1, 124)]
    for (base_y, amp, phase, lift), colour in zip(bands, CRESTS):
        crest = wave_points(base_y, amp, phase, lift)
        polygon = crest + [(SIZE, SIZE), (0, SIZE)]
        draw.polygon(polygon, fill=colour + (235,))
        draw.line(crest, fill=FOAM, width=7, joint="curve")
    # The lock dot rides the front crest near its high end.
    front = wave_points(286, 34, 3.1, 124)
    dot_x, dot_y = front[int(len(front) * 0.82)]
    draw.ellipse([dot_x - 26, dot_y - 26, dot_x + 26, dot_y + 26],
                 fill=LOCK, outline=FOAM, width=6)
    # Rising tick marks in the top-left sky.
    for i, height in enumerate((44, 74, 112)):
        x = 84 + i * 52
        draw.rounded_rectangle([x, 168 - height, x + 30, 168],
                               radius=9, fill=CRESTS[i] + (255,))
    img.save(OUT, format="PNG")
    print(f"wrote {OUT.name} {img.size[0]}x{img.size[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
