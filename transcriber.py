import logging
from typing import Tuple

import numpy as np
import torch

logger = logging.getLogger(__name__)


class Transcriber:
    def __init__(self):
        self._model = None

    def load(self, model_size: str = "large-v3") -> None:
        from faster_whisper import WhisperModel

        if torch.cuda.is_available():
            device, compute_type = "cuda", "float16"
        else:
            device, compute_type = "cpu", "int8"
            logger.warning("CUDA not available – falling back to CPU")

        logger.info("Loading Whisper %s  device=%s  compute=%s", model_size, device, compute_type)
        self._model = WhisperModel(model_size, device=device, compute_type=compute_type)
        logger.info("Whisper model ready")

    def _run(self, audio: np.ndarray, task: str, language: str | None,
             fast: bool = False) -> Tuple[str, str]:
        if self._model is None:
            raise RuntimeError("Transcriber not loaded")
        try:
            # fast=True → live partials (beam 1, no fallback): low latency.
            # fast=False → final paragraphs (beam 5, fallback): best accuracy.
            beam = 1 if fast else 5
            temperature = 0.0 if fast else [0.0, 0.2, 0.4]
            segments, info = self._model.transcribe(
                audio,
                beam_size=beam,
                task=task,
                language=language,
                vad_filter=True,
                vad_parameters={
                    "min_silence_duration_ms": 400,
                    "speech_pad_ms": 200,             # keep word edges → cleaner boundaries
                },
                condition_on_previous_text=False,     # avoids cross-chunk repetition loops
                # ── Hallucination filters (drop applause / music / silence garbage) ──
                no_speech_threshold=0.6,
                log_prob_threshold=-1.0,
                compression_ratio_threshold=2.4,
                temperature=temperature,
            )
            kept = [
                seg.text.strip()
                for seg in segments
                if getattr(seg, "no_speech_prob", 0.0) < 0.6 and seg.text.strip()
            ]
            text = " ".join(kept).strip()
            return text, info.language
        except Exception:
            logger.exception("Whisper error (task=%s)", task)
            return "", "unknown"

    def transcribe(self, audio: np.ndarray, fast: bool = False) -> Tuple[str, str]:
        """Transcribe → (original_text, detected_language)."""
        return self._run(audio, task="transcribe", language=None, fast=fast)

    def translate_to_english(self, audio: np.ndarray, fast: bool = False) -> str:
        """Use Whisper's built-in translation → English text.
        Far better quality than a separate NMT model because Whisper
        uses the audio directly rather than chaining two models."""
        text, _ = self._run(audio, task="translate", language=None, fast=fast)
        return text
