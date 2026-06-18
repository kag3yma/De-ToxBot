from __future__ import annotations

import logging
from typing import Any

from ..config import Settings

logger = logging.getLogger(__name__)


class OptionalToxicityClassifier:
    """Lazy wrapper around a Hugging Face text-classification model.

    Важно: нельзя просто искать строку "toxic" внутри label,
    потому что label "non-toxic" тоже содержит "toxic".
    """

    NEUTRAL_LABELS = {
        "neutral",
        "non-toxic",
        "nontoxic",
        "not_toxic",
        "not toxic",
        "non_toxic",
        "normal",
        "clean",
        "0",
        "label_0",
    }

    TOXIC_LABELS = {
        "toxic",
        "toxicity",
        "toxic_comment",
        "insult",
        "obscene",
        "threat",
        "identity_hate",
        "severe_toxic",
        "severe_toxicity",
        "negative",
        "1",
        "label_1",
    }

    def __init__(self, settings: Settings):
        self.settings = settings
        self._pipeline: Any | None = None
        self._failed = False

    def _load(self) -> Any | None:
        if not self.settings.ml_classifier_enabled or self._failed:
            return None
        if self._pipeline is not None:
            return self._pipeline

        try:
            from transformers import pipeline  # type: ignore

            self._pipeline = pipeline(
                "text-classification",
                model=self.settings.ml_classifier_model,
                tokenizer=self.settings.ml_classifier_model,
                device=self.settings.ml_device,
                top_k=None,
            )

            logger.info("ML classifier loaded: %s", self.settings.ml_classifier_model)
            return self._pipeline

        except Exception as exc:
            self._failed = True
            logger.warning("ML classifier disabled after load error: %s", exc)
            return None

    @staticmethod
    def _normalize_label(label: str) -> str:
        return (
            label.strip()
            .lower()
            .replace(" ", "_")
            .replace("-", "_")
        )

    def _is_neutral_label(self, label: str) -> bool:
        normalized = self._normalize_label(label)
        neutral = {self._normalize_label(x) for x in self.NEUTRAL_LABELS}
        return normalized in neutral

    def _is_toxic_label(self, label: str) -> bool:
        normalized = self._normalize_label(label)

        if self._is_neutral_label(normalized):
            return False

        toxic = {self._normalize_label(x) for x in self.TOXIC_LABELS}
        if normalized in toxic:
            return True

        toxic_markers = (
            "toxic",
            "toxicity",
            "insult",
            "obscene",
            "threat",
            "hate",
            "abuse",
            "negative",
        )

        return any(marker in normalized for marker in toxic_markers)

    def score(self, text: str) -> float | None:
        pipe = self._load()
        if pipe is None:
            return None

        try:
            output = pipe(text)
            labels = output[0] if output and isinstance(output[0], list) else output

            toxic_score = 0.0
            neutral_score = None

            for item in labels:
                label = str(item.get("label", ""))
                score = float(item.get("score", 0.0))

                if self._is_neutral_label(label):
                    neutral_score = score if neutral_score is None else max(neutral_score, score)
                    continue

                if self._is_toxic_label(label):
                    toxic_score = max(toxic_score, score)

            if toxic_score == 0.0 and neutral_score is not None:
                toxic_score = 1.0 - neutral_score

            return max(0.0, min(1.0, toxic_score))

        except Exception as exc:
            logger.warning("ML classifier inference error: %s", exc)
            return None