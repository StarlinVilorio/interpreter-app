"""
Legion Go translator — EN → ES via MarianMT on CPU.

ES → EN is handled by whisper.cpp's translate task on the GPU, so this CPU
model is only used for the English → Spanish direction. Per-sentence on a
Zen 4 CPU it is fast enough; partials use fewer beams to stay responsive.
"""

import logging

import torch

logger = logging.getLogger(__name__)

_EN_ES_MODEL = "Helsinki-NLP/opus-mt-tc-big-en-es"


class Translator:
    def __init__(self):
        self._model = None
        self._tokenizer = None
        self._device = "cpu"          # Legion Go: MarianMT runs on CPU

    def load(self) -> None:
        from transformers import MarianMTModel, MarianTokenizer

        logger.info("Loading MT %s (CPU) ...", _EN_ES_MODEL)
        self._tokenizer = MarianTokenizer.from_pretrained(_EN_ES_MODEL)
        self._model = MarianMTModel.from_pretrained(_EN_ES_MODEL).to(self._device)
        self._model.eval()
        try:
            torch.set_num_threads(max(1, (torch.get_num_threads() or 8)))
        except Exception:
            pass
        logger.info("MT en-es ready (CPU)")

    def translate(self, text: str, source_lang: str = "en", fast: bool = False) -> str:
        if not text or self._model is None:
            return text
        try:
            inputs = self._tokenizer(
                text, return_tensors="pt", padding=True,
                truncation=True, max_length=512,
            ).to(self._device)
            with torch.no_grad():
                out = self._model.generate(
                    **inputs,
                    num_beams=2 if fast else 5,   # fewer beams for live partials
                    no_repeat_ngram_size=3,
                    max_length=512,
                )
            return self._tokenizer.decode(out[0], skip_special_tokens=True)
        except Exception:
            logger.exception("Translation error")
            return text
