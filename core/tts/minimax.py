# -*- coding: utf-8 -*-
"""MiniMax text-to-speech (T2A v2).

MiniMax's API has changed shape across versions; this targets the
documented T2A v2 JSON endpoint, which returns the audio as a hex-encoded
string in `data.audio`. If MiniMax changes their contract, the raw
`base_resp` error message is surfaced to the UI so it's fixable without
digging through logs.
"""
from __future__ import annotations

import requests

API_URL = "https://api.minimax.chat/v1/t2a_v2"

VOICES = {
    "male-qn-qingse": "Nam trẻ (qingse)",
    "male-qn-jingying": "Nam lịch lãm (jingying)",
    "female-shaonv": "Nữ trẻ (shaonv)",
    "female-yujie": "Nữ trưởng thành (yujie)",
}

DEFAULT_VOICE_ID = "male-qn-qingse"


def synthesize(settings, text: str, voice_id: str, out_path: str) -> None:
    from . import TTSError

    if not settings.minimax_api_key or not settings.minimax_group_id:
        raise TTSError("Chưa cấu hình API key + Group ID của MiniMax — vào tab Cài đặt chung → Kết nối API.")

    resp = requests.post(
        API_URL,
        params={"GroupId": settings.minimax_group_id},
        headers={
            "Authorization": f"Bearer {settings.minimax_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": "speech-01-turbo",
            "text": text,
            "stream": False,
            "voice_setting": {
                "voice_id": voice_id or DEFAULT_VOICE_ID,
                "speed": 1.0,
                "vol": 1.0,
                "pitch": 0,
            },
            "audio_setting": {"sample_rate": 32000, "bitrate": 128000, "format": "mp3"},
        },
        timeout=120,
    )
    if resp.status_code != 200:
        raise TTSError(f"MiniMax lỗi {resp.status_code}: {resp.text[:500]}")

    data = resp.json()
    base_resp = data.get("base_resp", {})
    if base_resp.get("status_code", 0) != 0:
        raise TTSError(f"MiniMax lỗi: {base_resp.get('status_msg', 'không rõ lỗi')}")

    audio_hex = data.get("data", {}).get("audio", "")
    if not audio_hex:
        raise TTSError("MiniMax không trả về audio — phản hồi: " + str(data)[:500])

    try:
        audio_bytes = bytes.fromhex(audio_hex)
    except ValueError as e:
        raise TTSError(f"Không giải mã được audio từ MiniMax: {e}") from e

    with open(out_path, "wb") as f:
        f.write(audio_bytes)
