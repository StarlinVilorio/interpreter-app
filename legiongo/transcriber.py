"""
Legion Go transcriber — HTTP client to a local whisper.cpp server (Vulkan).

The model is loaded ONCE inside whisper-server.exe and stays warm on the AMD
Radeon 780M via the Vulkan backend, so each chunk is fast (no per-call reload).
This module just sends audio chunks and reads back text + detected language.
"""

import io
import logging
import re
import wave
from typing import Tuple

import numpy as np
import requests

logger = logging.getLogger(__name__)

# whisper.cpp annotates non-speech as bracketed tokens, e.g. [BLANK_AUDIO],
# [ Silence ], [MUSIC]. These are never real speech — strip them out.
_BRACKET = re.compile(r"\[[^\]]*\]")


def _clean(text: str) -> str:
    return _BRACKET.sub("", text).strip()

# whisper.cpp returns full language names; map the ones we care about.
_LANG_CODE = {
    "english": "en", "spanish": "es",
    "en": "en", "es": "es",
}


def _to_code(name: str) -> str:
    if not name:
        return "unknown"
    return _LANG_CODE.get(name.lower(), name.lower()[:2])


class Transcriber:
    def __init__(self, server_url: str = "http://127.0.0.1:8090"):
        self._url = server_url.rstrip("/")

    def load(self) -> None:
        # The model lives in whisper-server; nothing to load here.
        pass

    @staticmethod
    def _wav_bytes(audio: np.ndarray, sr: int = 16_000) -> bytes:
        pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm)
        return buf.getvalue()

    def _post(self, audio: np.ndarray, translate: bool, fast: bool) -> Tuple[str, str]:
        files = {"file": ("chunk.wav", self._wav_bytes(audio), "audio/wav")}
        data = {
            "response_format": "verbose_json",
            "temperature": "0.0",
            "beam_size": "1" if fast else "5",
            "translate": "true" if translate else "false",
            "no_speech_thold": "0.6",
        }
        try:
            r = requests.post(f"{self._url}/inference", files=files, data=data, timeout=60)
            r.raise_for_status()
            j = r.json()
        except Exception:
            logger.exception("whisper-server request failed")
            return "", "unknown"

        text = _clean(j.get("text") or "")
        lang = j.get("detected_language") or j.get("language") or "unknown"
        return text, _to_code(lang)

    def transcribe(self, audio: np.ndarray, fast: bool = False) -> Tuple[str, str]:
        """Transcribe → (original_text, detected_language)."""
        return self._post(audio, translate=False, fast=fast)

    def translate_to_english(self, audio: np.ndarray, fast: bool = False) -> str:
        """whisper.cpp translate task: audio → English text."""
        text, _ = self._post(audio, translate=True, fast=fast)
        return text
