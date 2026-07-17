# -*- coding: utf-8 -*-
"""Local speech-to-text via faster-whisper — no API key, model downloads
and caches on first use (~/.cache/huggingface by default)."""
from __future__ import annotations

MODEL_SIZES = ["tiny", "base", "small", "medium"]
DEFAULT_MODEL_SIZE = "small"

_model_cache: dict[str, object] = {}


def _get_model(model_size: str):
    if model_size not in _model_cache:
        from faster_whisper import WhisperModel
        _model_cache[model_size] = WhisperModel(model_size, device="cpu", compute_type="int8")
    return _model_cache[model_size]


def transcribe_words(audio_path: str, model_size: str = DEFAULT_MODEL_SIZE, language: str | None = "vi") -> list[dict]:
    """Returns word-level timestamps: [{"text", "start", "end"}, ...].

    Defaults to Vietnamese (this app's primary audience) rather than
    auto-detect: on short/ambiguous clips, Whisper's language auto-detect
    combined with the VAD pre-filter was observed to misdetect the
    language entirely and produce garbage text in unrelated scripts.
    Pass language=None to auto-detect anyway."""
    from . import STTError

    try:
        model = _get_model(model_size)
        segments, _info = model.transcribe(
            audio_path, language=language, word_timestamps=True, vad_filter=False,
        )
        words: list[dict] = []
        for seg in segments:
            for w in seg.words or []:
                text = w.word.strip()
                if text:
                    words.append({"text": text, "start": float(w.start), "end": float(w.end)})
        return words
    except Exception as e:  # noqa: BLE001
        raise STTError(f"Whisper lỗi khi nhận diện giọng nói: {e}") from e
