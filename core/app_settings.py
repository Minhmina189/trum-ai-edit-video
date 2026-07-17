# -*- coding: utf-8 -*-
"""App-wide settings: branding (logo/avatar) and API keys.

Unlike Project (per-project timeline), this is a single global record —
one logo, one avatar, one set of API keys for the whole app — stored
outside of projects/ so it isn't tied to any single video.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

APP_DATA_DIR = Path(__file__).resolve().parent.parent / "app_data"
BRANDING_DIR = APP_DATA_DIR / "branding"
MUSIC_LIBRARY_DIR = APP_DATA_DIR / "music_library"
COVER_TEMPLATES_DIR = APP_DATA_DIR / "cover_templates"
SETTINGS_PATH = APP_DATA_DIR / "settings.json"

NEON = (255, 240, 0)
DARK = (20, 20, 24)


@dataclass
class AppSettings:
    display_name: str = "Minh Mina"
    logo_filename: str = ""
    avatar_filename: str = ""
    elevenlabs_api_key: str = ""
    minimax_api_key: str = ""
    minimax_group_id: str = ""
    google_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @property
    def logo_path(self) -> Path | None:
        return _existing(self.logo_filename)

    @property
    def avatar_path(self) -> Path | None:
        return _existing(self.avatar_filename)

    def save(self) -> None:
        APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)

    @staticmethod
    def load() -> "AppSettings":
        if not SETTINGS_PATH.exists():
            return AppSettings()
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return AppSettings(**{**asdict(AppSettings()), **data})


def _existing(filename: str) -> Path | None:
    if not filename:
        return None
    p = BRANDING_DIR / filename
    return p if p.exists() else None


def _placeholder_logo_path() -> Path:
    p = BRANDING_DIR / "_placeholder_logo.png"
    if p.exists():
        return p
    BRANDING_DIR.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (320, 100), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 44, index=0)
    except OSError:
        font = ImageFont.load_default()
    d.text((0, 20), "TRÙM AI", font=font, fill=NEON + (255,))
    img.save(p)
    return p


def _placeholder_avatar_path() -> Path:
    p = BRANDING_DIR / "_placeholder_avatar.png"
    if p.exists():
        return p
    BRANDING_DIR.mkdir(parents=True, exist_ok=True)
    d_size = 160
    img = Image.new("RGBA", (d_size, d_size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([0, 0, d_size - 1, d_size - 1], fill=(40, 40, 46, 255), outline=NEON + (255,), width=4)
    # simple person glyph: head + shoulders
    d.ellipse([d_size * 0.34, d_size * 0.22, d_size * 0.66, d_size * 0.54], fill=NEON + (255,))
    d.pieslice([d_size * 0.12, d_size * 0.55, d_size * 0.88, d_size * 1.25], 180, 360, fill=NEON + (255,))
    img.save(p)
    return p


def logo_display_path(settings: AppSettings) -> Path:
    return settings.logo_path or _placeholder_logo_path()


def avatar_display_path(settings: AppSettings) -> Path:
    return settings.avatar_path or _placeholder_avatar_path()


# ---- Music library ----

def list_music_library() -> list[Path]:
    MUSIC_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    exts = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}
    return sorted(p for p in MUSIC_LIBRARY_DIR.iterdir() if p.suffix.lower() in exts)


def add_music_to_library(name: str, data: bytes) -> Path:
    MUSIC_LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    dest = MUSIC_LIBRARY_DIR / name
    dest.write_bytes(data)
    return dest


def remove_music_from_library(name: str) -> None:
    p = MUSIC_LIBRARY_DIR / name
    p.unlink(missing_ok=True)


# ---- Cover templates ----

def list_cover_templates() -> list[dict]:
    COVER_TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    for p in sorted(COVER_TEMPLATES_DIR.glob("*.json")):
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["_filename"] = p.name
        results.append(data)
    return results


def save_cover_template(name: str, lines: list[dict]) -> Path:
    COVER_TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    slug = name.strip().replace(" ", "_")[:40] or "template"
    dest = COVER_TEMPLATES_DIR / f"{slug}.json"
    with open(dest, "w", encoding="utf-8") as f:
        json.dump({"name": name, "lines": lines}, f, ensure_ascii=False, indent=2)
    return dest


def delete_cover_template(filename: str) -> None:
    p = COVER_TEMPLATES_DIR / filename
    p.unlink(missing_ok=True)
