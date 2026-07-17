# -*- coding: utf-8 -*-
"""Project persistence: each project is a folder under projects/<slug>/
with a source video, a project.json timeline, and a renders/ output dir."""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

PROJECTS_DIR = Path(__file__).resolve().parent.parent / "projects"


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9\-_]+", "-", name.strip()).strip("-").lower()
    return slug or "du-an"


@dataclass
class TimelineItem:
    id: str
    type: str  # key into core.effects.EFFECTS
    params: dict = field(default_factory=dict)

    @property
    def start(self) -> float:
        return float(self.params.get("start", 0.0))

    @property
    def duration(self) -> float:
        return float(self.params.get("duration", 0.0))


LOGO_BASE_WIDTH = 220

_CORNER_TO_XY = {
    "top-left": lambda w, m: (m, m),
    "top-right": lambda w, m: (1920 - w - m, m),
    "bottom-left": lambda w, m: (m, 1080 - w - m),
    "bottom-right": lambda w, m: (1920 - w - m, 1080 - w - m),
}


def _migrate_watermark_field(data: dict, kind: str, base_width: int) -> None:
    corner = data.pop(f"watermark_{kind}_corner", "top-left" if kind == "logo" else "top-right")
    width = data.pop(f"watermark_{kind}_width", base_width)
    margin = data.pop(f"watermark_{kind}_margin", 40)
    data[f"watermark_{kind}_scale"] = max(1, int(width / base_width * 100))
    fn = _CORNER_TO_XY.get(corner, _CORNER_TO_XY["top-left"])
    x, y = fn(width, margin)
    data[f"watermark_{kind}_x"] = max(0, x)
    data[f"watermark_{kind}_y"] = max(0, y)
    data[f"watermark_{kind}_rotate"] = 0.0


@dataclass
class Project:
    name: str
    slug: str
    source_filenames: list[str] = field(default_factory=list)  # ordered — concatenated in this order
    aspect_ratio: str = "16:9"
    skin_smooth: bool = True
    skin_smooth_strength: float = 1.0
    items: list[TimelineItem] = field(default_factory=list)

    # Audio mixer — each source has its own volume (1.0 = unity gain).
    original_audio_volume: float = 1.0
    voiceover: dict | None = None  # {provider, voice_id, script, filename}
    voiceover_volume: float = 1.0
    music_filename: str | None = None
    music_volume: float = 0.5
    music_loop: bool = True

    watermark_enabled: bool = False
    watermark_logo_filename: str | None = None
    watermark_logo_scale: int = 100
    watermark_logo_x: int = 40
    watermark_logo_y: int = 40
    watermark_logo_rotate: float = 0.0

    output_quality: str = "1080p"

    script_filename: str | None = None
    script_text: str = ""

    caption_y_position: float = 0.87
    caption_font_name: str = "segoeuib"
    caption_font_size: int = 46
    caption_bg_color: str = "Không"
    caption_stroke_width: int = 2
    caption_stroke_color: str = "Đen"
    caption_text_color: str = "Trắng"
    caption_highlight_color: str = "Neon vàng"
    caption_preset: str = ""
    captions_style: str = ""

    cover_lines: list[dict] | None = None
    cover_enabled: bool = False
    cover_duration: float = 0.5

    @property
    def folder(self) -> Path:
        return PROJECTS_DIR / self.slug

    @property
    def source_paths(self) -> list[Path]:
        return [self.folder / f for f in self.source_filenames if (self.folder / f).exists()]

    @property
    def source_path(self) -> Path | None:
        """First source clip — used for a quick single-clip preview/thumbnail."""
        paths = self.source_paths
        return paths[0] if paths else None

    def add_source(self, filename: str) -> None:
        self.source_filenames.append(filename)

    def remove_source(self, filename: str) -> None:
        self.source_filenames = [f for f in self.source_filenames if f != filename]
        (self.folder / filename).unlink(missing_ok=True)

    def total_source_duration(self) -> float:
        from core import ffmpeg_utils as fu
        total = 0.0
        for p in self.source_paths:
            try:
                total += fu.probe_duration(p)
            except fu.FfmpegError:
                pass
        return total

    @property
    def voiceover_path(self) -> Path | None:
        if not self.voiceover or not self.voiceover.get("filename"):
            return None
        p = self.folder / self.voiceover["filename"]
        return p if p.exists() else None

    @property
    def script_path(self) -> Path | None:
        if not self.script_filename:
            return None
        p = self.folder / self.script_filename
        return p if p.exists() else None

    @property
    def watermark_logo_path(self) -> Path | None:
        if not self.watermark_logo_filename:
            return None
        p = self.folder / self.watermark_logo_filename
        return p if p.exists() else None

    @property
    def music_path(self) -> Path | None:
        if not self.music_filename:
            return None
        p = self.folder / self.music_filename
        return p if p.exists() else None

    @property
    def renders_dir(self) -> Path:
        d = self.folder / "renders"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def add_item(self, type_: str, params: dict) -> TimelineItem:
        item = TimelineItem(id=uuid.uuid4().hex[:8], type=type_, params=params)
        self.items.append(item)
        return item

    def remove_item(self, item_id: str) -> None:
        self.items = [i for i in self.items if i.id != item_id]

    def clear_captions(self) -> None:
        self.items = [i for i in self.items if i.type != "caption"]

    def sorted_items(self) -> list[TimelineItem]:
        return sorted(self.items, key=lambda i: i.start)

    def thumbnail_path(self) -> Path | None:
        if not self.source_path or not self.source_path.exists():
            return None
        thumb = self.folder / "thumb.jpg"
        if not thumb.exists():
            from core import ffmpeg_utils as fu
            try:
                fu.extract_thumbnail(self.source_path, thumb, at=min(1.0, fu.probe_duration(self.source_path) / 2))
            except fu.FfmpegError:
                return None
        return thumb if thumb.exists() else None

    def render_count(self) -> int:
        renders = self.folder / "renders"
        return len(list(renders.glob("final_*.mp4"))) if renders.exists() else 0

    def last_modified(self) -> float:
        meta = self.folder / "project.json"
        return meta.stat().st_mtime if meta.exists() else 0.0

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        with open(self.folder / "project.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @staticmethod
    def load(slug: str) -> "Project":
        path = PROJECTS_DIR / slug / "project.json"
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        items = [TimelineItem(**i) for i in data.pop("items", [])]

        # Migrate old single-source-clip schema (source_filename: str|None).
        old_single = data.pop("source_filename", None)
        if old_single and not data.get("source_filenames"):
            data["source_filenames"] = [old_single]

        # Migrate corner-based watermark → transform-based (scale/x/y/rotate).
        if "watermark_logo_corner" in data and "watermark_logo_scale" not in data:
            _migrate_watermark_field(data, "logo", base_width=220)

        # Strip removed avatar watermark fields from old projects.
        for old_key in ("watermark_avatar_scale", "watermark_avatar_x",
                        "watermark_avatar_y", "watermark_avatar_rotate",
                        "watermark_avatar_corner", "watermark_avatar_width",
                        "watermark_avatar_margin"):
            data.pop(old_key, None)

        known_fields = {f.name for f in Project.__dataclass_fields__.values()}
        data = {k: v for k, v in data.items() if k in known_fields}

        proj = Project(**data)
        proj.items = items
        return proj

    @staticmethod
    def create(name: str) -> "Project":
        slug = slugify(name)
        base_slug = slug
        n = 2
        while (PROJECTS_DIR / slug).exists():
            slug = f"{base_slug}-{n}"
            n += 1
        proj = Project(name=name, slug=slug)
        proj.save()
        return proj

    def delete(self) -> None:
        import shutil
        if self.folder.exists():
            shutil.rmtree(self.folder)

    @staticmethod
    def list_all() -> list[str]:
        if not PROJECTS_DIR.exists():
            return []
        return sorted(
            p.name for p in PROJECTS_DIR.iterdir()
            if p.is_dir() and (p / "project.json").exists()
        )
