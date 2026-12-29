#!/usr/bin/env python3
"""Render the agent avatar (512x512 PNG, Pillow, no network).

The picture is a small visual summary of the book: three layered
swells for the three concentrated names, a gold marker where a
profit lock would bank the split, and three rising bars in the
corner for the 50/30/20 weights. Everything is computed from fixed
numbers, so re-running produces identical pixels.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

CANVAS = 512
TARGET = Path(__file__).resolve().parent / "avatar.png"

BACKDROP = (6, 28, 48)
HALO = (12, 62, 98)
SWELL_COLOURS = ((20, 110, 158), (30, 168, 200), (96, 224, 238))
CREST_LINE = (235, 252, 255)
LOCK_GOLD = (255, 193, 58)


def crest_points(baseline: float, amplitude: float, phase: float,
                 rise: float) -> list[tuple[float, float]]:
    """Sample one swell crest left to right, climbing as it goes."""
    points: list[tuple[float, float]] = []
    steps = 128
    for index in range(steps + 1):
        fraction = index / steps
        x = fraction * CANVAS
        y = (baseline - rise * fraction
             + amplitude * math.sin(phase + fraction * math.tau * 1.3))
        points.append((x, y))
    return points


def draw_backdrop(draw: ImageDraw.ImageDraw) -> None:
    """Soft concentric halos behind the swells."""
    centre = CANVAS / 2
    for radius, alpha in ((242, 40), (202, 34), (162, 28)):
        draw.ellipse(
            [centre - radius, centre - radius,
             centre + radius, centre + radius],
            fill=HALO + (alpha,),
        )


# (baseline, amplitude, phase, rise) per swell, back to front.
SWELLS = (
    (384, 24, 0.6, 64),
    (342, 28, 1.9, 92),
    (300, 32, 3.4, 120),
)


def draw_swells(draw: ImageDraw.ImageDraw) -> list[tuple[float, float]]:
    """Fill each swell to the bottom edge; return the front crest."""
    front: list[tuple[float, float]] = []
    for spec, colour in zip(SWELLS, SWELL_COLOURS):
        crest = crest_points(*spec)
        draw.polygon(crest + [(CANVAS, CANVAS), (0, CANVAS)],
                     fill=colour + (232,))
        draw.line(crest, fill=CREST_LINE, width=6, joint="curve")
        front = crest
    return front


def draw_lock_marker(draw: ImageDraw.ImageDraw,
                     front_crest: list[tuple[float, float]]) -> None:
    """Gold disc riding the front crest, near its high end."""
    x, y = front_crest[int(len(front_crest) * 0.84)]
    radius = 25
    draw.ellipse([x - radius, y - radius, x + radius, y + radius],
                 fill=LOCK_GOLD, outline=CREST_LINE, width=6)


def draw_weight_bars(draw: ImageDraw.ImageDraw) -> None:
    """Three corner bars echoing the 50/30/20 position weights."""
    heights = (104, 68, 42)
    floor = 168
    for index, height in enumerate(heights):
        left = 76 + index * 52
        draw.rounded_rectangle(
            [left, floor - height, left + 30, floor],
            radius=9,
            fill=SWELL_COLOURS[index] + (255,),
        )


def render() -> Path:
    image = Image.new("RGB", (CANVAS, CANVAS), BACKDROP)
    draw = ImageDraw.Draw(image, "RGBA")
    draw_backdrop(draw)
    front_crest = draw_swells(draw)
    draw_lock_marker(draw, front_crest)
    draw_weight_bars(draw)
    image.save(TARGET, format="PNG")
    return TARGET


def main() -> int:
    written = render()
    print(f"wrote {written.name} {CANVAS}x{CANVAS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
