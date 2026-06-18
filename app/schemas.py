from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ModerationAction = Literal["allow", "rewrite", "block"]


@dataclass(slots=True)
class ModerationResult:
    action: ModerationAction
    toxicity_score: float
    reason: str
    matched_terms: list[str] = field(default_factory=list)
    normalized_text: str = ""
    source: str = "rule_threshold"


@dataclass(slots=True)
class RewriteResult:
    ok: bool
    text: str = ""
    reason: str = ""
    source: str = "fallback"


@dataclass(slots=True)
class IncomingMessage:
    peer_id: int
    user_id: int
    text: str
    vk_message_id: int | None = None
    conversation_message_id: int | None = None
    event_id: str | None = None
    raw_event: dict | None = None
