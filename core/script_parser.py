# -*- coding: utf-8 -*-
"""Parse Vietnamese video editing scripts into structured scenes.

Expected format (flexible):

    Cảnh 1: "Người xưa dạy rằng: tâm không động, gió chẳng làm lay."
    Prompt:
    Một người đứng vững giữa cơn gió mạnh...
    Style Lock:
    Hình minh họa 2D phong cách cổ Á Đông...
    Scene:
    Người có nội tâm vững vàng...

    Cảnh 2: "Nước chảy mãi thì đá cũng mòn."
    ...

Also handles simpler numbered formats:
    1. Lời thoại đầu tiên
    2. Lời thoại thứ hai
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Scene:
    index: int
    narration: str
    prompt: str = ""
    style: str = ""
    description: str = ""


_QUOTE_OPEN = '[““”„«]'
_QUOTE_CLOSE = '[““”„»]'

_SCENE_HEADER = re.compile(
    r'[Cc][aả]nh\s+(\d+)\s*[:：]\s*' + _QUOTE_OPEN + r'(.+?)' + _QUOTE_CLOSE,
    re.DOTALL,
)

_FIELD_BOUNDARY = re.compile(
    r'\n\s*(?:Prompt|Style\s*Lock|Scene|[Cc][aả]nh\s+\d+)\s*[:：]',
    re.IGNORECASE,
)


def parse_script(text: str) -> list[Scene]:
    if not text or not text.strip():
        return []

    splits = list(_SCENE_HEADER.finditer(text))
    if not splits:
        return _parse_simple(text)

    scenes: list[Scene] = []
    for i, m in enumerate(splits):
        idx = int(m.group(1))
        narration = m.group(2).strip()

        block_start = m.end()
        block_end = splits[i + 1].start() if i + 1 < len(splits) else len(text)
        block = text[block_start:block_end]

        scenes.append(Scene(
            index=idx,
            narration=narration,
            prompt=_extract(block, "Prompt"),
            style=_extract(block, r"Style\s*Lock"),
            description=_extract(block, "Scene"),
        ))

    return scenes


def _extract(block: str, field: str) -> str:
    pattern = (
        rf"(?:^|\n)\s*{field}\s*[:：]\s*\n?"
        rf"(.*?)"
        rf"(?=\n\s*(?:Prompt|Style\s*Lock|Scene|[Cc][aả]nh\s+\d+)\s*[:：]|\Z)"
    )
    m = re.search(pattern, block, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else ""


def _parse_simple(text: str) -> list[Scene]:
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
    scenes: list[Scene] = []
    for i, line in enumerate(lines):
        m = re.match(r"(\d+)[.)]\s*(.+)", line)
        if m:
            scenes.append(Scene(index=int(m.group(1)), narration=m.group(2).strip()))
        else:
            scenes.append(Scene(index=i + 1, narration=line))
    return scenes


def scenes_to_narration(scenes: list[Scene]) -> str:
    return "\n".join(s.narration for s in scenes)
