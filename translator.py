import logging

import torch

logger = logging.getLogger(__name__)

# EN → ES is the only pair handled here.
# ES → EN is done by Whisper's built-in translate task (higher quality),
# so we don't waste VRAM / startup time loading a second MT model.
#
# opus-mt-tc-big-en-es is markedly better than the small opus-mt-en-es:
# bigger transformer, trained on far more data, much more fluent output.
_EN_ES_MODEL = "Helsinki-NLP/opus-mt-tc-big-en-es"


class Translator:
    def __init__(self):
        self._model = None
        self._tokenizer = None
        self._device = "cuda" if torch.cuda.is_available() else "cpu"

    def load(self) -> None:
        from transformers import MarianMTModel, MarianTokenizer

        logger.info("Loading MT %s …", _EN_ES_MODEL)
        self._tokenizer = MarianTokenizer.from_pretrained(_EN_ES_MODEL)
        model = MarianMTModel.from_pretrained(_EN_ES_MODEL).to(self._device)
        if self._device == "cuda":
            model = model.half()          # fp16 → faster, fits easily alongside Whisper
        model.eval()
        self._model = model
        logger.info("MT en-es ready")

    def translate(self, text: str, source_lang: str = "en") -> str:
        """Translate English text → Spanish. Returns the input on error."""
        if not text or self._model is None:
            return text

        try:
            inputs = self._tokenizer(
                text,
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=512,
            ).to(self._device)

            with torch.no_grad():
                output_ids = self._model.generate(
                    **inputs,
                    num_beams=5,                # better, more fluent output
                    no_repeat_ngram_size=3,     # kills "gracias gracias gracias" loops
                    max_length=512,
                    length_penalty=1.0,
                )

            return self._tokenizer.decode(output_ids[0], skip_special_tokens=True)
        except Exception:
            logger.exception("Translation error")
            return text
