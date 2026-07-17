# -*- coding: utf-8 -*-
"""Cover text rendering — draws styled text onto a PIL RGBA image.

Extracted from app.py so that pipeline.py can use it without circular imports.
"""
from __future__ import annotations

from PIL import Image as PILImage, ImageDraw as PILDraw, ImageFont as PILFont, ImageFilter

from core.effects.caption_word import _font_path

COLOR_PRESETS: dict[str, tuple[int, int, int]] = {
    "Đỏ đậm": (220, 30, 30),
    "Trắng": (255, 255, 255),
    "Neon vàng": (255, 240, 0),
    "Đen": (0, 0, 0),
    "Cam": (255, 140, 0),
    "Xanh dương": (30, 120, 255),
    "Xanh lá": (30, 200, 80),
    "Tím": (160, 50, 240),
    "Vàng gold": (218, 165, 32),
    "Hồng": (255, 80, 150),
}


def _draw_single(bg, text, line, pw, ph, tx, ty, font, fill, stroke_c, stroke_w, effect):
    tmp_draw = PILDraw.Draw(bg)
    bbox = tmp_draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    ox, oy = -bbox[0], -bbox[1]

    if effect == "heavy_stroke":
        heavy = max(stroke_w, int(line["size"] * 0.08))
        layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = PILDraw.Draw(layer)
        ld.text((tx + ox, ty + oy), text, font=font,
                fill=fill + (255,), stroke_width=heavy,
                stroke_fill=stroke_c + (255,))
        bg.alpha_composite(layer)

    elif effect == "shadow":
        sd = int(line["size"] * 0.06)
        layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = PILDraw.Draw(layer)
        ld.text((tx + ox + sd, ty + oy + sd), text, font=font,
                fill=(0, 0, 0, 160))
        ld.text((tx + ox, ty + oy), text, font=font,
                fill=fill + (255,), stroke_width=stroke_w,
                stroke_fill=stroke_c + (255,))
        bg.alpha_composite(layer)

    elif effect == "long_shadow":
        depth = int(line["size"] * 0.12)
        layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = PILDraw.Draw(layer)
        for d in range(depth, 0, -1):
            alpha = int(120 * (1 - d / depth))
            ld.text((tx + ox + d, ty + oy + d), text, font=font,
                    fill=(0, 0, 0, alpha))
        ld.text((tx + ox, ty + oy), text, font=font,
                fill=fill + (255,), stroke_width=stroke_w,
                stroke_fill=stroke_c + (255,))
        bg.alpha_composite(layer)

    elif effect == "3d":
        depth = int(line["size"] * 0.08)
        layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = PILDraw.Draw(layer)
        dark = tuple(max(0, c - 80) for c in fill)
        for d in range(depth, 0, -1):
            ld.text((tx + ox + d, ty + oy + d), text, font=font,
                    fill=dark + (255,), stroke_width=max(1, stroke_w),
                    stroke_fill=(0, 0, 0, 255))
        ld.text((tx + ox, ty + oy), text, font=font,
                fill=fill + (255,), stroke_width=stroke_w,
                stroke_fill=stroke_c + (255,))
        bg.alpha_composite(layer)

    elif effect == "neon":
        glow_color = fill
        layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = PILDraw.Draw(layer)
        for r in range(3, 0, -1):
            glow_w = int(line["size"] * 0.04 * r)
            alpha = int(60 / r)
            ld.text((tx + ox, ty + oy), text, font=font,
                    fill=(0, 0, 0, 0), stroke_width=glow_w,
                    stroke_fill=glow_color + (alpha,))
        layer = layer.filter(ImageFilter.GaussianBlur(radius=int(line["size"] * 0.06)))
        bg.alpha_composite(layer)
        draw2 = PILDraw.Draw(bg)
        draw2.text((tx + ox, ty + oy), text, font=font,
                   fill=(255, 255, 255, 255), stroke_width=max(1, stroke_w),
                   stroke_fill=glow_color + (255,))

    elif effect == "plate":
        pad_h, pad_v = int(line["size"] * 0.4), int(line["size"] * 0.25)
        plate_w = tw + pad_h * 2
        plate_h = th + pad_v * 2
        layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = PILDraw.Draw(layer)
        px1 = tx - pad_h
        py1 = ty - pad_v
        ld.rounded_rectangle(
            [px1, py1, px1 + plate_w, py1 + plate_h],
            radius=int(line["size"] * 0.2),
            fill=stroke_c + (200,),
        )
        ld.text((tx + ox, ty + oy), text, font=font,
                fill=fill + (255,))
        bg.alpha_composite(layer)

    elif effect == "gradient_stroke":
        heavy = max(stroke_w, int(line["size"] * 0.06))
        layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        ld = PILDraw.Draw(layer)
        ld.text((tx + ox, ty + oy), text, font=font,
                fill=(0, 0, 0, 0), stroke_width=heavy,
                stroke_fill=stroke_c + (255,))
        grad = PILImage.new("RGBA", (tw + heavy * 2, th + heavy * 2), (0, 0, 0, 0))
        gd = PILDraw.Draw(grad)
        top_c = fill
        bot_c = tuple(max(0, c - 100) for c in fill)
        for row in range(grad.height):
            ratio = row / max(1, grad.height - 1)
            r = int(top_c[0] + (bot_c[0] - top_c[0]) * ratio)
            g = int(top_c[1] + (bot_c[1] - top_c[1]) * ratio)
            b = int(top_c[2] + (bot_c[2] - top_c[2]) * ratio)
            gd.line([(0, row), (grad.width, row)], fill=(r, g, b, 255))
        text_mask = PILImage.new("L", (pw, ph), 0)
        md = PILDraw.Draw(text_mask)
        md.text((tx + ox, ty + oy), text, font=font, fill=255)
        full_grad = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        full_grad.paste(grad, (tx - heavy, ty - heavy))
        text_layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
        text_layer.paste(full_grad, mask=text_mask)
        bg.alpha_composite(layer)
        bg.alpha_composite(text_layer)

    else:
        draw = PILDraw.Draw(bg)
        draw.text((tx + ox, ty + oy), text, font=font,
                  fill=fill + (255,), stroke_width=stroke_w,
                  stroke_fill=stroke_c + (255,))


def draw_cover_text(bg, line, pw, ph):
    raw = line["text"].strip()
    if not raw:
        return

    font = PILFont.truetype(_font_path(line["font"]), line["size"])
    tmp_draw = PILDraw.Draw(bg)

    text_lines = raw.split("\n")
    text_lines = [l for l in text_lines if l.strip()]
    if not text_lines:
        return

    spacing_mult = line.get("line_spacing", 1.2)
    line_heights = []
    line_widths = []
    for tl in text_lines:
        bbox = tmp_draw.textbbox((0, 0), tl, font=font)
        line_widths.append(bbox[2] - bbox[0])
        line_heights.append(bbox[3] - bbox[1])

    base_h = max(line_heights) if line_heights else line["size"]
    step = int(base_h * spacing_mult)
    total_h = step * (len(text_lines) - 1) + base_h

    center_x = int(pw * line["x"] / 100)
    center_y = int(ph * line["y"] / 100)
    start_y = center_y - total_h // 2

    text_bg_name = line.get("text_bg", "Không")
    if text_bg_name and text_bg_name != "Không":
        bg_color = COLOR_PRESETS.get(text_bg_name, None)
        if bg_color:
            pad_h = int(line["size"] * 0.4)
            pad_v = int(line["size"] * 0.25)
            radius = int(line["size"] * 0.2)
            for idx, tl in enumerate(text_lines):
                lw = line_widths[idx]
                lh = line_heights[idx]
                tx = center_x - lw // 2
                ty = start_y + step * idx
                bg_layer = PILImage.new("RGBA", (pw, ph), (0, 0, 0, 0))
                bd = PILDraw.Draw(bg_layer)
                bd.rounded_rectangle(
                    [tx - pad_h, ty - pad_v, tx + lw + pad_h, ty + lh + pad_v],
                    radius=radius, fill=bg_color + (180,),
                )
                bg.alpha_composite(bg_layer)

    fill = COLOR_PRESETS.get(line["color"], (255, 255, 255))
    stroke_c = COLOR_PRESETS.get(line.get("stroke_color", "Đen"), (0, 0, 0))
    stroke_w = line.get("stroke", 0)
    effect = line.get("effect", "none")

    for idx, tl in enumerate(text_lines):
        lw = line_widths[idx]
        tx = center_x - lw // 2
        ty = start_y + step * idx
        _draw_single(bg, tl, line, pw, ph, tx, ty,
                     font, fill, stroke_c, stroke_w, effect)
