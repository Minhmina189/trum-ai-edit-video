# -*- coding: utf-8 -*-
"""TTS provider registry — the extension point for AI voiceover.

To add a new provider: create core/tts/your_provider.py with a
`VOICES: dict[str, str]` (voice_id -> display label) and a
`synthesize(settings: AppSettings, text: str, voice_id: str, out_path: str) -> None`
function that raises TTSError on failure. Then register it below.
"""
from __future__ import annotations

from . import elevenlabs, minimax, google


class TTSError(RuntimeError):
    pass


PROVIDERS = {
    "elevenlabs": {
        "label": "ElevenLabs",
        "module": elevenlabs,
        "help": "Giọng tự nhiên, đa ngôn ngữ. Cần API key ElevenLabs (Cài đặt chung → Kết nối API).",
    },
    "google": {
        "label": "Google",
        "module": google,
        "help": "Giọng Google Cloud Text-to-Speech, mạnh về tiếng Việt. Cần API key Google (Cài đặt chung → Kết nối API).",
    },
    "minimax": {
        "label": "MiniMax",
        "module": minimax,
        "help": "Giọng đa dạng tiếng Trung/Anh. Cần API key + Group ID của MiniMax.",
    },
}
