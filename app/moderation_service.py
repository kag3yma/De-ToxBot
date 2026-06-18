from __future__ import annotations

import re
from pathlib import Path

from .config import Settings
from .ml.toxicity_classifier import OptionalToxicityClassifier
from .schemas import ModerationResult


class ModerationService:
    def __init__(self, settings: Settings, classifier: OptionalToxicityClassifier | None = None):
        self.settings = settings
        self.classifier = classifier or OptionalToxicityClassifier(settings)
        self.banned_words = self._load_banned_words()
        self._word_patterns = [self._compile_word_pattern(word) for word in self.banned_words]

        self.aggressive_patterns: list[tuple[re.Pattern[str], float, str]] = [
            (re.compile(r"\b(ненавижу|презираю)\b", re.IGNORECASE), 0.35, "aggressive_verb"),
            (re.compile(r"\b(угрожаю|угроза|расправ)\w*\b", re.IGNORECASE), 0.45, "threat_marker"),
            (re.compile(r"\b(заткнись|исчезни|убирайся)\b", re.IGNORECASE), 0.50, "direct_aggression"),
            (re.compile(r"\b(дурак|идиот|тупой|ничтожество)\w*\b", re.IGNORECASE), 0.45, "insult_marker"),
        ]

    def _load_banned_words(self) -> list[str]:
        words = [w.strip().lower() for w in self.settings.banned_words if w.strip()]
        path = Path(self.settings.banned_words_file)
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                words.append(line.lower())
        # keep order but remove duplicates
        seen: set[str] = set()
        result: list[str] = []
        for word in words:
            word = self.normalize(word)
            if word and word not in seen:
                seen.add(word)
                result.append(word)
        return result

    @staticmethod
    def normalize(text: str) -> str:
        text = text.replace("ё", "е").replace("Ё", "Е")
        text = text.lower()
        text = re.sub(r"\s+", " ", text).strip()
        return text

    @staticmethod
    def _compile_word_pattern(word: str) -> re.Pattern[str]:
        escaped = re.escape(word)
        # Russian/Latin word boundaries without breaking on punctuation.
        return re.compile(rf"(?<![\wа-яА-ЯёЁ]){escaped}(?![\wа-яА-ЯёЁ])", re.IGNORECASE)

    def contains_banned_words(self, text: str) -> list[str]:
        normalized = self.normalize(text)
        matched: list[str] = []
        for word, pattern in zip(self.banned_words, self._word_patterns):
            if pattern.search(normalized):
                matched.append(word)
        return matched

    def heuristic_score(self, text: str) -> tuple[float, list[str]]:
        normalized = self.normalize(text)
        reasons: list[str] = []
        score = 0.0

        for pattern, weight, reason in self.aggressive_patterns:
            if pattern.search(normalized):
                score += weight
                reasons.append(reason)

        if re.search(r"!{2,}|\?{2,}", text):
            score += 0.10
            reasons.append("repeated_punctuation")

        letters = [ch for ch in text if ch.isalpha()]
        upper = [ch for ch in letters if ch.isupper()]
        if len(letters) >= 8 and len(upper) / max(1, len(letters)) >= 0.65:
            score += 0.15
            reasons.append("caps_lock")

        # Longer aggressively marked messages usually have higher risk.
        if len(normalized) > 80 and reasons:
            score += 0.10
            reasons.append("long_conflict_text")

        return max(0.0, min(1.0, score)), reasons

    def moderate(self, text: str) -> ModerationResult:
        normalized = self.normalize(text)
        if not normalized:
            return ModerationResult(action="allow", toxicity_score=0.0, reason="empty_text", normalized_text=normalized)

        matched = self.contains_banned_words(text)
        if matched and self.settings.rule_block_enabled:
            return ModerationResult(
                action="block",
                toxicity_score=1.0,
                reason="banned_word",
                matched_terms=matched,
                normalized_text=normalized,
                source="rule_based",
            )

        ml_score = self.classifier.score(text)
        heuristic_score, heuristic_reasons = self.heuristic_score(text)
        score = ml_score if ml_score is not None else heuristic_score
        source = "ml_classifier" if ml_score is not None else "heuristic_threshold"

        if matched:
            score = max(score, 0.65)
            heuristic_reasons.append("banned_word_soft")

        if score >= self.settings.block_threshold:
            action = "block"
        elif score >= self.settings.rewrite_threshold or score >= self.settings.toxicity_threshold:
            action = "rewrite"
        else:
            action = "allow"

        reason_parts = heuristic_reasons or (["threshold_exceeded"] if action != "allow" else ["no_violation"])
        return ModerationResult(
            action=action,
            toxicity_score=round(score, 4),
            reason=",".join(dict.fromkeys(reason_parts)),
            matched_terms=matched,
            normalized_text=normalized,
            source=source,
        )
