# -*- coding: utf-8 -*-
"""Turns an arbitrary uploaded photo into a circular, ring-bordered avatar —
used both for the app header and the video watermark, so the two stay
visually consistent."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

NEON = (255, 240, 0)


def circularize(src_path: str | Path, out_path: str | Path, size: int = 320, ring_width: int = 8) -> None:
    img = Image.open(src_path).convert("RGBA")
    w, h = img.size
    side = min(w, h)
    left, top = (w - side) // 2, (h - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)

    ss = 4
    mask_big = Image.new("L", (size * ss, size * ss), 0)
    ImageDraw.Draw(mask_big).ellipse([0, 0, size * ss - 1, size * ss - 1], fill=255)
    mask = mask_big.resize((size, size), Image.LANCZOS)

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)

    d = ImageDraw.Draw(out)
    d.ellipse([ring_width / 2, ring_width / 2, size - ring_width / 2, size - ring_width / 2], outline=NEON + (255,), width=ring_width)

    out.save(out_path)
