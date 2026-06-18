from __future__ import annotations

import re

from .config import Settings
from .ml.detox_generator import OptionalDetoxGenerator
from .schemas import RewriteResult


class RewriteService:
    def __init__(self, settings: Settings, generator: OptionalDetoxGenerator | None = None):
        self.settings = settings
        self.generator = generator or OptionalDetoxGenerator(settings)

    def rewrite(self, text: str, matched_terms: list[str] | None = None) -> RewriteResult:
        ml_text = self.generator.rewrite(text)
        if ml_text:
            return RewriteResult(ok=True, text=ml_text, reason="ml_rewrite", source="ml")

        fallback = self._fallback_rewrite(text, matched_terms or [])
        if fallback:
            return RewriteResult(ok=True, text=fallback, reason="rule_fallback_rewrite", source="rule_fallback")
        return RewriteResult(ok=False, reason="rewrite_failed", source="rule_fallback")

    def _fallback_rewrite(self, text: str, matched_terms: list[str]) -> str:
        cleaned = text.strip()
        cleaned = re.sub(r"[!]{2,}", ".", cleaned)
        cleaned = re.sub(r"[?]{2,}", "?", cleaned)

        for term in matched_terms:
            if not term:
                continue
            cleaned = re.sub(re.escape(term), "", cleaned, flags=re.IGNORECASE)

        replacements = {
            r"\bзаткнись\b": "давай обсудим спокойнее",
            r"\bубирайся\b": "давай продолжим без конфликта",
            r"\bисчезни\b": "давай продолжим без конфликта",
            r"\bдурак\w*\b": "не согласен",
            r"\bидиот\w*\b": "не согласен",
            r"\bтупой\w*\b": "спорный",
            r"\bничтожество\w*\b": "не согласен",
            r"\bненавижу\b": "мне не нравится",
        }
        for pattern, replacement in replacements.items():
            cleaned = re.sub(pattern, replacement, cleaned, flags=re.IGNORECASE)

        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.!?")
        if len(cleaned) < self.settings.min_rewrite_len or cleaned.lower() == text.strip().lower():
            return "Прошу продолжить обсуждение в нейтральной форме без оскорблений."

        if not cleaned.endswith((".", "!", "?")):
            cleaned += "."
        return cleaned[: self.settings.max_rewrite_len]
