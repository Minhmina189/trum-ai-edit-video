# -*- coding: utf-8 -*-
"""Speech-to-text provider registry — mirrors core/tts's shape.

To add a new provider: create core/stt/your_provider.py with a
`transcribe_words(audio_path: str, **kwargs) -> list[dict]` function
returning word-level timestamps as
`[{"text": str, "start": float, "end": float}, ...]`, then register it below.
"""
from __future__ import annotations

from . import whisper_local


class STTError(RuntimeError):
    pass


PROVIDERS = {
    "whisper_local": {
        "label": "Whisper (chạy local)",
        "module": whisper_local,
        "help": "Miễn phí, chạy ngay trên máy — lần đầu dùng sẽ tải model (~150MB-1.5GB).",
    },
}
