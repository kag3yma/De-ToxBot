from __future__ import annotations

import logging
from typing import Any

from ..config import Settings

logger = logging.getLogger(__name__)


class OptionalDetoxGenerator:
    """Lazy wrapper around a seq2seq detoxification model."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._tokenizer: Any | None = None
        self._model: Any | None = None
        self._failed = False

    def _load(self) -> bool:
        if not self.settings.ml_rewrite_enabled or self._failed:
            return False
        if self._model is not None and self._tokenizer is not None:
            return True
        try:
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # type: ignore

            self._tokenizer = AutoTokenizer.from_pretrained(self.settings.ml_rewrite_model)
            self._model = AutoModelForSeq2SeqLM.from_pretrained(self.settings.ml_rewrite_model)
            return True
        except Exception as exc:  # pragma: no cover - optional dependency path
            self._failed = True
            logger.warning("ML rewrite disabled after load error: %s", exc)
            return False

    def rewrite(self, text: str) -> str | None:
        if not self._load():
            return None
        assert self._tokenizer is not None and self._model is not None
        try:
            inputs = self._tokenizer(text, return_tensors="pt", truncation=True, max_length=256)
            outputs = self._model.generate(
                **inputs,
                max_length=self.settings.max_rewrite_len,
                num_beams=4,
                do_sample=False,
                early_stopping=True,
            )
            return self._tokenizer.decode(outputs[0], skip_special_tokens=True).strip()
        except Exception as exc:  # pragma: no cover - optional dependency path
            logger.warning("ML rewrite inference error: %s", exc)
            return None
