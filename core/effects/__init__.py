# -*- coding: utf-8 -*-
"""Effect registry — the extension point for this app.

To add a new effect later:
1. Create core/effects/your_effect.py with a `build(params: dict, out_path: str) -> None`
   function and a `DEFAULT_PARAMS: dict` constant.
2. Add an entry to EFFECTS below. `kind` is "overlay" (drawn on top of the
   whole timeline at a start/duration) or "segment" (replaces a slice of the
   base footage, like the circular PiP).
3. It will automatically show up in the editor UI's "+ Add" menu and in the
   render pipeline — no other file needs to change.
"""
from __future__ import annotations

from . import keyword_tag, corner_badge, hook_overlay, pip_circle, caption_word

EFFECTS = {
    "keyword": {
        "label": "Keyword callout",
        "kind": "overlay",
        "module": keyword_tag,
        "help": "Chữ nổi bật ngắn, đồng bộ với từ khóa đang nói (4-8 lần/video).",
        "manual": True,
    },
    "badge": {
        "label": "Corner badge",
        "kind": "overlay",
        "module": corner_badge,
        "help": "Huy hiệu góc màn hình cho số liệu ngắn (vd '1 TUẦN').",
        "manual": True,
    },
    "hook": {
        "label": "Hook mở đầu",
        "kind": "overlay",
        "module": hook_overlay,
        "help": "Hiệu ứng chữ mở đầu ~2s, luôn bắt đầu ở giây 0.",
        "manual": True,
    },
    "pip": {
        "label": "Circular PiP",
        "kind": "segment",
        "module": pip_circle,
        "help": "Thay một đoạn video gốc bằng khung tròn PiP + nền thương hiệu.",
        "manual": True,
    },
    "caption": {
        "label": "Phụ đề tự động",
        "kind": "overlay",
        "module": caption_word,
        "help": "Phụ đề sinh tự động từ giọng nói — thêm ở mục 📝 Phụ đề tự động, không thêm tay ở đây.",
        "manual": False,  # generated in bulk by the auto-caption feature, not the "+ Thêm hiệu ứng" form
    },
}

# Caption animation styles (shown as a style gallery, like CapCut's).
CAPTION_STYLES = {
    "highlight": {
        "label": "Từ nổi bật (karaoke)",
        "help": "Mỗi từ sáng màu neon đúng lúc được nói, giống hiệu ứng karaoke.",
    },
    "simple": {
        "label": "Khối chữ đơn giản",
        "help": "Cả cụm từ hiện cùng lúc trên nền tối, không có từ nổi bật riêng.",
    },
}
