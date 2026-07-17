# -*- coding: utf-8 -*-
"""Auto-caption overlay generator — renders one caption "chunk" (a few
words grouped by core/captions grouping logic) as a full-frame transparent
overlay, word-timed against the actual speech.

Unlike the other effects, `params["words"]` holds per-word timestamps
*relative to the chunk's own start* (0 = chunk start) — this is what lets
the "highlight" style light up the currently-spoken word.
"""
from __future__ import annotations

import os
import tempfile

from PIL import Image, ImageDraw, ImageFont

from core.ffmpeg_utils import W, H, FPS, RunLog, run

FONTS_DIR = r"C:\Windows\Fonts"

AVAILABLE_FONTS: dict[str, dict] = {
    "segoeuib": {"label": "Segoe UI Bold", "file": "segoeuib.ttf"},
    "arialbd": {"label": "Arial Bold", "file": "arialbd.ttf"},
    "impact": {"label": "Impact", "file": "impact.ttf"},
    "verdanab": {"label": "Verdana Bold", "file": "verdanab.ttf"},
    "calibrib": {"label": "Calibri Bold", "file": "calibrib.ttf"},
    "tahoma": {"label": "Tahoma", "file": "tahoma.ttf"},
    "timesbd": {"label": "Times New Roman Bold", "file": "timesbd.ttf"},
    "georgiab": {"label": "Georgia Bold", "file": "georgiab.ttf"},
    "comic": {"label": "Comic Sans MS", "file": "comic.ttf"},
    "consola": {"label": "Consolas", "file": "consola.ttf"},
}

WHITE = (255, 255, 255)
NEON = (255, 240, 0)
PLATE_RGBA = (12, 12, 12, 165)

WORD_GAP = 16
PAD_H, PAD_V = 26, 14
RADIUS = 14

REVEAL = 0.15
FADE = 0.15

DEFAULT_PARAMS = {
    "words": [{"text": "VÍ", "start": 0.0, "end": 0.3}, {"text": "DỤ", "start": 0.3, "end": 0.6}],
    "start": 0.0,
    "duration": 0.6,
    "style": "highlight",
}


def _font_path(name: str) -> str:
    entry = AVAILABLE_FONTS.get(name, AVAILABLE_FONTS["segoeuib"])
    return os.path.join(FONTS_DIR, entry["file"])


def ease_out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _measure(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int, tuple]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1], bbox


CAPTION_PRESETS: dict[str, dict] = {
    "classic_white": {"label": "Trắng viền đen", "text": (255, 255, 255), "highlight": (255, 240, 0), "stroke": (0, 0, 0), "stroke_w": 2, "bg": None},
    "neon_yellow": {"label": "Neon vàng", "text": (255, 240, 0), "highlight": (255, 80, 150), "stroke": (0, 0, 0), "stroke_w": 3, "bg": None},
    "white_red_stroke": {"label": "Trắng viền đỏ", "text": (255, 255, 255), "highlight": (255, 240, 0), "stroke": (220, 30, 30), "stroke_w": 3, "bg": None},
    "white_blue_stroke": {"label": "Trắng viền xanh", "text": (255, 255, 255), "highlight": (30, 120, 255), "stroke": (30, 120, 255), "stroke_w": 3, "bg": None},
    "black_on_white": {"label": "Đen trên trắng", "text": (0, 0, 0), "highlight": (220, 30, 30), "stroke": (0, 0, 0), "stroke_w": 0, "bg": (255, 255, 255, 200)},
    "white_on_red": {"label": "Trắng trên đỏ", "text": (255, 255, 255), "highlight": (255, 240, 0), "stroke": (0, 0, 0), "stroke_w": 0, "bg": (220, 30, 30, 220)},
    "green_neon": {"label": "Xanh lá neon", "text": (30, 200, 80), "highlight": (255, 255, 255), "stroke": (0, 0, 0), "stroke_w": 3, "bg": None},
    "orange_bold": {"label": "Cam đậm", "text": (255, 140, 0), "highlight": (255, 255, 255), "stroke": (0, 0, 0), "stroke_w": 3, "bg": None},
    "purple_glow": {"label": "Tím phát sáng", "text": (200, 130, 255), "highlight": (255, 255, 255), "stroke": (80, 20, 140), "stroke_w": 3, "bg": None},
    "gold_luxury": {"label": "Vàng gold", "text": (218, 165, 32), "highlight": (255, 255, 255), "stroke": (80, 50, 0), "stroke_w": 3, "bg": None},
    "pink_pop": {"label": "Hồng nổi bật", "text": (255, 80, 150), "highlight": (255, 255, 255), "stroke": (0, 0, 0), "stroke_w": 3, "bg": None},
    "white_on_black": {"label": "Trắng trên đen", "text": (255, 255, 255), "highlight": (255, 240, 0), "stroke": (0, 0, 0), "stroke_w": 0, "bg": (0, 0, 0, 200)},
    "cyan_modern": {"label": "Cyan hiện đại", "text": (0, 220, 220), "highlight": (255, 255, 255), "stroke": (0, 0, 0), "stroke_w": 2, "bg": None},
    "red_bold": {"label": "Đỏ đậm", "text": (220, 30, 30), "highlight": (255, 255, 255), "stroke": (0, 0, 0), "stroke_w": 3, "bg": None},
    "white_on_green": {"label": "Trắng trên xanh", "text": (255, 255, 255), "highlight": (255, 240, 0), "stroke": (0, 0, 0), "stroke_w": 0, "bg": (30, 120, 60, 220)},
    "blue_on_white": {"label": "Xanh trên trắng", "text": (30, 80, 200), "highlight": (220, 30, 30), "stroke": (0, 0, 0), "stroke_w": 0, "bg": (255, 255, 255, 210)},
}


def fit_font_size(words, font_name, base_size, max_w):
    """Scale down font_size if the line of words exceeds max_w."""
    size = base_size
    while size > 16:
        font = ImageFont.truetype(_font_path(font_name), size, index=0)
        meas = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        total = sum(_measure(meas, w["text"], font)[0] for w in words)
        total += WORD_GAP * max(0, len(words) - 1) + PAD_H * 2
        if total <= max_w:
            return size
        size -= 2
    return size


def build(params: dict, out_path: str, log: RunLog | None = None) -> None:
    words = params.get("words") or DEFAULT_PARAMS["words"]
    duration = float(params.get("duration", DEFAULT_PARAMS["duration"]))
    style = params.get("style", DEFAULT_PARAMS["style"])
    cw = int(params.get("_w", W))
    ch = int(params.get("_h", H))

    y_pct = float(params.get("_caption_y", 0.87))
    font_name = params.get("_font_name", "segoeuib")
    font_size = int(params.get("_font_size", 46))
    caption_bg_rgba = params.get("_caption_bg_rgba")
    stroke_width = int(params.get("_stroke_width", 2))
    stroke_color = params.get("_stroke_color", (0, 0, 0))
    text_color = params.get("_text_color", WHITE)
    highlight_color = params.get("_highlight_color", NEON)

    uniform_size = params.get("_uniform_font_size")
    if uniform_size:
        font_size = int(uniform_size)
    else:
        max_line_w = int(cw * 0.92)
        font_size = fit_font_size(words, font_name, font_size, max_line_w)

    cx = cw // 2
    cy = int(ch * y_pct)

    font = ImageFont.truetype(_font_path(font_name), font_size, index=0)
    meas = ImageDraw.Draw(Image.new("RGBA", (10, 10)))

    word_sizes = []
    total_w = 0
    max_h = 0
    for w in words:
        tw, th, bbox = _measure(meas, w["text"], font)
        word_sizes.append((tw, th, bbox))
        total_w += tw
        max_h = max(max_h, th)
    total_w += WORD_GAP * max(0, len(words) - 1)

    total_frames = max(1, int(round(duration * FPS)))

    with tempfile.TemporaryDirectory() as frames_dir:
        for i in range(total_frames):
            t = i / float(FPS)
            canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))

            if t < REVEAL:
                alpha = ease_out_cubic(clamp01(t / REVEAL))
            elif t > duration - FADE:
                alpha = 1.0 - ease_out_cubic(clamp01((t - (duration - FADE)) / FADE))
            else:
                alpha = 1.0

            if alpha > 0.0:
                extra_pad = stroke_width * 2
                line = Image.new("RGBA", (total_w + PAD_H * 2 + extra_pad, max_h + PAD_V * 2 + extra_pad), (0, 0, 0, 0))
                ld = ImageDraw.Draw(line)
                plate_color = caption_bg_rgba if caption_bg_rgba else PLATE_RGBA
                if style == "simple" or caption_bg_rgba:
                    ld.rounded_rectangle(
                        [0, 0, line.width - 1, line.height - 1],
                        radius=RADIUS, fill=tuple(plate_color),
                    )

                x = PAD_H + stroke_width
                for (w, (tw, th, bbox)) in zip(words, word_sizes):
                    active = style == "highlight" and w["start"] <= t < w["end"]
                    color = highlight_color if (style == "highlight" and active) else text_color
                    ld.text(
                        (x - bbox[0], PAD_V + stroke_width - bbox[1]),
                        w["text"], font=font, fill=color + (255,),
                        stroke_width=stroke_width,
                        stroke_fill=stroke_color + (255,) if stroke_width > 0 else None,
                    )
                    x += tw + WORD_GAP

                if alpha < 0.999:
                    r, g, b, a = line.split()
                    a = a.point(lambda p, m=alpha: int(p * m))
                    line = Image.merge("RGBA", (r, g, b, a))

                px = int(round(cx - line.width / 2.0))
                py = int(round(cy - line.height / 2.0))
                canvas.alpha_composite(line, (max(0, px), max(0, py)))

            canvas.save(os.path.join(frames_dir, "f_%04d.png" % i))

        cmd = [
            "ffmpeg", "-y", "-framerate", str(FPS),
            "-i", os.path.join(frames_dir, "f_%04d.png"),
            "-c:v", "prores_ks", "-profile:v", "4444",
            "-pix_fmt", "yuva444p10le", "-r", str(FPS),
            out_path,
        ]
        run(cmd, log)
