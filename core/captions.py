# -*- coding: utf-8 -*-
"""Auto-caption orchestration: speech-to-text → group words into short
caption chunks → add them as "caption" TimelineItems on the project.

Kept separate from core/effects/caption_word.py (which only renders one
already-grouped chunk) and core/stt/ (which only transcribes) so each piece
stays independently testable/swappable.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from core import ffmpeg_utils as fu
from core.project import Project

MAX_WORDS_PER_CHUNK = 6
MAX_CHUNK_DURATION = 3.0
PAUSE_BREAK_SECONDS = 0.5


def group_words_into_chunks(words: list[dict]) -> list[dict]:
    """Groups flat word list into caption chunks. Each chunk:
    {"start": abs_start, "duration": abs_duration,
     "words": [{"text","start","end"}, ...]}  (word start/end relative to chunk start)."""
    chunks: list[dict] = []
    current: list[dict] = []

    def flush():
        if not current:
            return
        chunk_start = current[0]["start"]
        chunk_end = current[-1]["end"]
        chunks.append({
            "start": chunk_start,
            "duration": max(0.3, chunk_end - chunk_start + 0.05),
            "words": [
                {"text": w["text"], "start": w["start"] - chunk_start, "end": w["end"] - chunk_start}
                for w in current
            ],
        })

    for w in words:
        if current:
            gap = w["start"] - current[-1]["end"]
            duration_if_added = w["end"] - current[0]["start"]
            if gap > PAUSE_BREAK_SECONDS or len(current) >= MAX_WORDS_PER_CHUNK or duration_if_added > MAX_CHUNK_DURATION:
                flush()
                current = []
        current.append(w)
    flush()
    return chunks


def get_caption_source_audio(project: Project, tmp_dir: Path) -> Path:
    """Picks the audio to transcribe: the AI/uploaded voiceover if present
    (that's what viewers will actually hear), otherwise the combined
    original source audio."""
    if project.voiceover_path:
        return project.voiceover_path
    if not project.source_paths:
        raise FileNotFoundError("Chưa có video nguồn hoặc giọng nói để tạo phụ đề.")
    audio_path = tmp_dir / "caption_audio.wav"
    fu.extract_combined_audio(project.source_paths, audio_path)
    return audio_path


def generate_captions(project: Project, style: str, model_size: str, on_progress=None) -> int:
    """Runs STT + grouping, replaces any existing auto-captions with the
    new ones, saves the project. Returns the number of caption chunks
    created."""
    from core import stt as stt_pkg

    def prog(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    with tempfile.TemporaryDirectory(prefix="trumai_caption_") as tmp:
        tmp = Path(tmp)
        prog("Trích xuất âm thanh…")
        audio_path = get_caption_source_audio(project, tmp)

        prog("Nhận diện giọng nói (Whisper) — có thể mất một lúc lần đầu…")
        words = stt_pkg.PROVIDERS["whisper_local"]["module"].transcribe_words(str(audio_path), model_size=model_size)
        if not words:
            raise stt_pkg.STTError("Không nhận diện được lời nói nào trong audio.")

        prog(f"Gom {len(words)} từ thành các cụm phụ đề…")
        chunks = group_words_into_chunks(words)

        project.clear_captions()
        for chunk in chunks:
            project.add_item("caption", {
                "words": chunk["words"],
                "start": round(chunk["start"], 3),
                "duration": round(chunk["duration"], 3),
                "style": style,
            })
        project.captions_style = style
        project.save()
        prog(f"Đã tạo {len(chunks)} cụm phụ đề.")
        return len(chunks)
