# -*- coding: utf-8 -*-
"""ElevenLabs text-to-speech.

Voice IDs below are ElevenLabs' well-known premade voices (public IDs from
their docs) — "Adam" is the default per the creator's request. If ElevenLabs
renames/retires a ready-made voice, override the ID in the UI's "Voice ID
tùy chỉnh" field.
"""
from __future__ import annotations

import requests

API_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"

VOICES = {
    "pNInz6obpgDQGcFmaJgB": "Adam (nam, trầm ấm)",
    "21m00Tcm4TlvDq8ikWAM": "Rachel (nữ, tự nhiên)",
    "ErXwobaYiN019PkySvjV": "Antoni (nam, ấm)",
    "EXAVITQu4vr4xnSDxMaL": "Bella (nữ, trẻ)",
}

DEFAULT_VOICE_ID = "pNInz6obpgDQGcFmaJgB"


def synthesize(settings, text: str, voice_id: str, out_path: str) -> None:
    from . import TTSError

    if not settings.elevenlabs_api_key:
        raise TTSError("Chưa cấu hình API key ElevenLabs — vào tab Cài đặt chung → Kết nối API.")

    resp = requests.post(
        API_URL.format(voice_id=voice_id or DEFAULT_VOICE_ID),
        headers={
            "xi-api-key": settings.elevenlabs_api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        json={
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        },
        timeout=120,
    )
    if resp.status_code != 200:
        raise TTSError(f"ElevenLabs lỗi {resp.status_code}: {resp.text[:500]}")
    with open(out_path, "wb") as f:
        f.write(resp.content)
