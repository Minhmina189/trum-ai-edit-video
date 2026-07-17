# -*- coding: utf-8 -*-
"""Circular picture-in-picture segment generator — adapted from the
video-brand-kit skill. Unlike the other effects, this is a "segment" kind:
it replaces a slice of the base footage rather than drawing on top of it.
"""
from __future__ import annotations

import os
import tempfile

from PIL import Image, ImageDraw, ImageFilter

from core.ffmpeg_utils import W, H, RunLog, run

NEON = (255, 240, 0)
BASE = (27, 24, 18, 255)
GRID = (50, 45, 32, 255)

DEFAULT_PARAMS = {
    "start": 10.0,
    "duration": 6.0,
    "cx": 430,
    "cy": 540,
    "img_d": 480,
    "ring_t": 3,
    "ring_alpha": 200,
    "crop": "1080:1080:420:0",
}


def build_assets(tmpdir: str, cx: int, cy: int, img_d: int, ring_t: int, ring_alpha: int, pw: int = W, ph: int = H) -> tuple[str, str, str, int]:
    canvas_d = img_d + ring_t * 4 + 8

    bg = Image.new("RGBA", (pw, ph), BASE)

    glow = Image.new("L", (pw, ph), 0)
    gd = ImageDraw.Draw(glow)
    max_r = 1500
    for i in range(max_r, 0, -8):
        a = int(20 * (1 - i / max_r) ** 2)
        gd.ellipse([cx - i, cy - i, cx + i, cy + i], fill=a)
    glow = glow.filter(ImageFilter.GaussianBlur(110))
    glow_layer = Image.new("RGBA", (pw, ph), NEON + (0,))
    glow_layer.putalpha(glow)
    bg = Image.alpha_composite(bg, glow_layer)

    wash = Image.new("RGBA", (pw, ph), NEON + (10,))
    bg = Image.alpha_composite(bg, wash)

    grid_layer = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid_layer)
    horizon = int(ph * 0.30)
    step = 60
    for x in range(0, pw + 1, step):
        gdraw.line([(x, horizon), (x, ph)], fill=GRID[:3] + (22,), width=1)
    for y in range(horizon, ph + 1, step):
        frac = (y - horizon) / float(ph - horizon)
        a = int(6 + 22 * frac)
        gdraw.line([(0, y), (pw, y)], fill=GRID[:3] + (a,), width=1)
    grid_layer = grid_layer.filter(ImageFilter.GaussianBlur(0.6))
    bg = Image.alpha_composite(bg, grid_layer)

    bg_path = os.path.join(tmpdir, "bg.png")
    bg.convert("RGB").save(bg_path)

    ss = 4
    mask_big = Image.new("L", (img_d * ss, img_d * ss), 0)
    md = ImageDraw.Draw(mask_big)
    md.ellipse([0, 0, img_d * ss - 1, img_d * ss - 1], fill=255)
    mask = mask_big.resize((img_d, img_d), Image.LANCZOS)
    mask_path = os.path.join(tmpdir, "mask.png")
    mask.save(mask_path)

    ring_big = Image.new("RGBA", (canvas_d * ss, canvas_d * ss), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring_big)
    img_r = img_d / 2.0
    ring_bbox_r = (img_r + ring_t / 2.0) * ss
    c = canvas_d * ss / 2.0
    rd.ellipse(
        [c - ring_bbox_r, c - ring_bbox_r, c + ring_bbox_r, c + ring_bbox_r],
        outline=NEON + (ring_alpha,), width=int(round(ring_t * ss)),
    )
    ring = ring_big.resize((canvas_d, canvas_d), Image.LANCZOS)
    ring_path = os.path.join(tmpdir, "ring.png")
    ring.save(ring_path)

    return bg_path, mask_path, ring_path, canvas_d


def build(params: dict, source: str, out_path: str, log: RunLog | None = None) -> None:
    """Builds the PiP-composited replacement clip for [start, start+duration)
    of `source`. `params["start"]`/`params["duration"]` are absolute
    timestamps into `source` (the segment being replaced)."""
    ss = float(params.get("start", DEFAULT_PARAMS["start"]))
    duration = float(params.get("duration", DEFAULT_PARAMS["duration"]))
    cx = int(params.get("cx", DEFAULT_PARAMS["cx"]))
    cy = int(params.get("cy", DEFAULT_PARAMS["cy"]))
    img_d = int(params.get("img_d", DEFAULT_PARAMS["img_d"]))
    ring_t = int(params.get("ring_t", DEFAULT_PARAMS["ring_t"]))
    ring_alpha = int(params.get("ring_alpha", DEFAULT_PARAMS["ring_alpha"]))
    crop = params.get("crop", DEFAULT_PARAMS["crop"])

    pw = int(params.get("_w", W))
    ph = int(params.get("_h", H))

    with tempfile.TemporaryDirectory() as tmpdir:
        bg_path, mask_path, ring_path, canvas_d = build_assets(tmpdir, cx, cy, img_d, ring_t, ring_alpha, pw, ph)
        overlay_x = cx - canvas_d // 2
        overlay_y = cy - canvas_d // 2
        mask_offset = ring_t * 2 + 4

        crop_w, crop_h, crop_x, crop_y = str(crop).split(":")

        filter_complex = (
            f"[0:v]scale={pw}:-2,crop={crop_w}:{crop_h}:{crop_x}:{crop_y},scale={img_d}:{img_d}[face];"
            f"[face][2:v]alphamerge[facea];"
            f"[1:v][facea]overlay=x={overlay_x + mask_offset}:y={overlay_y + mask_offset}[bg1];"
            f"[bg1][3:v]overlay=x={overlay_x}:y={overlay_y}[outv]"
        )

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(ss), "-i", str(source), "-t", str(duration),
            "-loop", "1", "-t", str(duration), "-i", bg_path,
            "-loop", "1", "-t", str(duration), "-i", mask_path,
            "-loop", "1", "-t", str(duration), "-i", ring_path,
            "-filter_complex", filter_complex,
            "-map", "[outv]", "-map", "0:a",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "24",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart",
            str(out_path),
        ]
        run(cmd, log)
