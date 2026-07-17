# -*- coding: utf-8 -*-
"""Google Cloud Text-to-Speech.

Uses a plain API key (not OAuth), so it fits the same "paste key, call
REST endpoint" pattern as the other providers. Voice names below are
Google's WaveNet/Neural2 presets — Vietnamese first since that's this
creator's primary language, plus a couple of English options.
"""
from __future__ import annotations

import base64

import requests

API_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"

VOICES = {
    "vi-VN-Neural2-D": "Tiếng Việt - Nam (Neural2-D)",
    "vi-VN-Neural2-A": "Tiếng Việt - Nữ (Neural2-A)",
    "vi-VN-Wavenet-B": "Tiếng Việt - Nam (Wavenet-B)",
    "vi-VN-Wavenet-C": "Tiếng Việt - Nữ (Wavenet-C)",
    "en-US-Neural2-D": "English - Male (Neural2-D)",
    "en-US-Neural2-F": "English - Female (Neural2-F)",
}

DEFAULT_VOICE_ID = "vi-VN-Neural2-D"


def _language_code(voice_id: str) -> str:
    parts = voice_id.split("-")
    return "-".join(parts[:2]) if len(parts) >= 2 else "vi-VN"


def synthesize(settings, text: str, voice_id: str, out_path: str) -> None:
    from . import TTSError

    if not settings.google_api_key:
        raise TTSError("Chưa cấu hình API key Google — vào tab Cài đặt chung → Kết nối API.")

    voice_id = voice_id or DEFAULT_VOICE_ID
    resp = requests.post(
        API_URL,
        params={"key": settings.google_api_key},
        json={
            "input": {"text": text},
            "voice": {"languageCode": _language_code(voice_id), "name": voice_id},
            "audioConfig": {"audioEncoding": "MP3"},
        },
        timeout=60,
    )
    if resp.status_code != 200:
        raise TTSError(f"Google TTS lỗi {resp.status_code}: {resp.text[:500]}")

    data = resp.json()
    audio_b64 = data.get("audioContent")
    if not audio_b64:
        raise TTSError("Google TTS không trả về audio — phản hồi: " + str(data)[:500])

    with open(out_path, "wb") as f:
        f.write(base64.b64decode(audio_b64))
