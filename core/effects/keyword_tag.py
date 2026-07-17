# -*- coding: utf-8 -*-
"""Keyword-callout overlay generator.

Adapted from the video-brand-kit skill's helpers/keyword_tag.py — same
rendering logic, refactored into a build(params, out_path) function so the
app can call it directly instead of shelling out to a CLI.
"""
from __future__ import annotations

import os
import tempfile

from PIL import Image, ImageDraw, ImageFont

from core.ffmpeg_utils import W, H, FPS, RunLog, run

FONT_PATH = r"C:\Windows\Fonts\segoeuib.ttf"

WHITE = (255, 255, 255)
PLATE_RGBA = (12, 12, 12, 165)

PAD_H, PAD_V = 28, 16
RADIUS = 16

DEFAULT_PARAMS = {
    "text": "EDIT VIDEO",
    "start": 2.0,
    "duration": 1.4,
    "font_size": 40,
    "center_x": 960,
    "center_y": 995,
}

REVEAL = 0.3
FADE = 0.3


def ease_out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    if t < 0.5:
        return 4 * t ** 3
    return 1 - (-2 * t + 2) ** 3 / 2


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def render_tile(text: str, font_size: int) -> Image.Image:
    font = ImageFont.truetype(FONT_PATH, font_size, index=0)
    meas = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    bbox = meas.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    w, h = tw + 2 * PAD_H, th + 2 * PAD_V
    margin = 8
    tile = Image.new("RGBA", (w + margin * 2, h + margin * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    rect = [margin, margin, w + margin, h + margin]
    d.rounded_rectangle(rect, radius=RADIUS, fill=PLATE_RGBA)
    tx = margin + PAD_H - bbox[0]
    ty = margin + PAD_V - bbox[1]
    d.text((tx, ty), text, font=font, fill=WHITE + (255,))
    return tile


def build(params: dict, out_path: str, log: RunLog | None = None) -> None:
    text = params.get("text", DEFAULT_PARAMS["text"])
    duration = float(params.get("duration", DEFAULT_PARAMS["duration"]))
    font_size = int(params.get("font_size", DEFAULT_PARAMS["font_size"]))
    center_x = int(params.get("center_x", DEFAULT_PARAMS["center_x"]))
    center_y = int(params.get("center_y", DEFAULT_PARAMS["center_y"]))

    tile = render_tile(text, font_size)
    tw, th = tile.size
    total_frames = max(1, int(round(duration * FPS)))

    with tempfile.TemporaryDirectory() as frames_dir:
        for i in range(total_frames):
            t = i / float(FPS)
            canvas = Image.new("RGBA", (int(params.get("_w", W)), int(params.get("_h", H))), (0, 0, 0, 0))

            if t < REVEAL:
                e = ease_out_cubic(clamp01(t / REVEAL))
                scale, alpha = 0.9 + 0.1 * e, e
            elif t > duration - FADE:
                e = ease_in_out_cubic(clamp01((t - (duration - FADE)) / FADE))
                scale, alpha = 1.0, 1.0 - e
            else:
                scale, alpha = 1.0, 1.0

            if alpha > 0.0:
                nw, nh = max(1, int(round(tw * scale))), max(1, int(round(th * scale)))
                scaled = tile.resize((nw, nh), Image.LANCZOS)
                if alpha < 0.999:
                    r, g, b, a = scaled.split()
                    a = a.point(lambda p, m=alpha: int(p * m))
                    scaled = Image.merge("RGBA", (r, g, b, a))
                px = int(round(center_x - nw / 2.0))
                py = int(round(center_y - nh / 2.0))
                canvas.alpha_composite(scaled, (px, py))

            canvas.save(os.path.join(frames_dir, "f_%04d.png" % i))

        cmd = [
            "ffmpeg", "-y", "-framerate", str(FPS),
            "-i", os.path.join(frames_dir, "f_%04d.png"),
            "-c:v", "prores_ks", "-profile:v", "4444",
            "-pix_fmt", "yuva444p10le", "-r", str(FPS),
            out_path,
        ]
        run(cmd, log)
