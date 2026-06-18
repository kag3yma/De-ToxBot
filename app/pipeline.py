from __future__ import annotations

import logging
from typing import Any

from .commands import CommandService
from .config import Settings
from .database import Database
from .moderation_service import ModerationService
from .rewrite_service import RewriteService
from .schemas import IncomingMessage, ModerationResult
from .vk_client import VKClient

logger = logging.getLogger(__name__)


class ModerationPipeline:
    def __init__(
        self,
        *,
        settings: Settings,
        db: Database,
        vk: VKClient,
        moderation: ModerationService,
        rewrite: RewriteService,
        commands: CommandService,
    ):
        self.settings = settings
        self.db = db
        self.vk = vk
        self.moderation = moderation
        self.rewrite = rewrite
        self.commands = commands

    async def process_event(self, event: dict[str, Any]) -> str:
        event_type = event.get("type")
        event_id = str(event.get("event_id") or event.get("eventId") or "") or None

        if event_type == "confirmation":
            return self.settings.vk_confirmation_code

        if self.settings.skip_duplicate_events and self.db.is_event_processed(event_id):
            return "ok"

        try:
            if event_type == "message_new":
                message = self._extract_message(event)
                if message is not None:
                    await self.process_message(message)
            return "ok"
        except Exception as exc:
            logger.exception("Pipeline error")
            message_context = self._extract_message(event, safe=True)
            self.db.insert_error(
                event_id=event_id,
                peer_id=message_context.peer_id if message_context else None,
                user_id=message_context.user_id if message_context else None,
                error=exc,
                raw_event=event,
            )
            return "ok"
        finally:
            self.db.mark_event_processed(event_id, event_type)

    def _extract_message(self, event: dict[str, Any], safe: bool = False) -> IncomingMessage | None:
        try:
            obj = event.get("object", {})
            message = obj.get("message", obj if isinstance(obj, dict) else {})
            if not isinstance(message, dict):
                return None
            return IncomingMessage(
                peer_id=int(message.get("peer_id") or 0),
                user_id=int(message.get("from_id") or 0),
                text=str(message.get("text") or ""),
                vk_message_id=self._optional_int(message.get("id")),
                conversation_message_id=self._optional_int(message.get("conversation_message_id")),
                event_id=str(event.get("event_id") or event.get("eventId") or "") or None,
                raw_event=event,
            )
        except Exception:
            if safe:
                return None
            raise

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        if value is None or value == "":
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    async def process_message(self, message: IncomingMessage) -> None:
        if message.peer_id == 0 or message.user_id == 0:
            raise ValueError("message peer_id/from_id is missing")

        row_id = self.db.insert_message(
            peer_id=message.peer_id,
            user_id=message.user_id,
            text=message.text,
            vk_message_id=message.vk_message_id,
            conversation_message_id=message.conversation_message_id,
            raw_event=message.raw_event,
        )

        if not message.text.strip():
            self.db.insert_decision(
                message_row_id=row_id,
                peer_id=message.peer_id,
                user_id=message.user_id,
                action="allow",
                toxicity_score=0.0,
                reason="empty_text",
            )
            return

        if await self.commands.handle(peer_id=message.peer_id, user_id=message.user_id, text=message.text):
            self.db.insert_decision(
                message_row_id=row_id,
                peer_id=message.peer_id,
                user_id=message.user_id,
                action="allow",
                toxicity_score=0.0,
                reason="admin_command",
            )
            return

        result = self.moderation.moderate(message.text)
        rewritten_text: str | None = None

        if result.action == "allow":
            self.db.insert_decision(
                message_row_id=row_id,
                peer_id=message.peer_id,
                user_id=message.user_id,
                action=result.action,
                toxicity_score=result.toxicity_score,
                reason=result.reason,
                matched_terms=result.matched_terms,
            )
            return

        if result.action == "rewrite":
            rewritten_text = await self._handle_rewrite(message, result)
            if rewritten_text is None and self.settings.rewrite_fallback_action == "block":
                result = ModerationResult(
                    action="block",
                    toxicity_score=max(result.toxicity_score, self.settings.block_threshold),
                    reason=result.reason + ",rewrite_fallback_to_block",
                    matched_terms=result.matched_terms,
                    normalized_text=result.normalized_text,
                    source=result.source,
                )

        if result.action == "block":
            await self._delete_original(message)
            self.db.increment_warning(message.user_id)
            if self.settings.send_warnings and self.settings.vk_enabled:
                await self.vk.send_message(message.peer_id, "Сообщение удалено: нарушены правила общения.")

        self.db.insert_decision(
            message_row_id=row_id,
            peer_id=message.peer_id,
            user_id=message.user_id,
            action=result.action,
            toxicity_score=result.toxicity_score,
            reason=result.reason,
            matched_terms=result.matched_terms,
            rewritten_text=rewritten_text,
        )

    async def _handle_rewrite(self, message: IncomingMessage, result: ModerationResult) -> str | None:
        rewrite_result = self.rewrite.rewrite(message.text, result.matched_terms)
        if not rewrite_result.ok or not rewrite_result.text:
            return None

        second_check = self.moderation.moderate(rewrite_result.text)
        if second_check.action == "block" or second_check.toxicity_score >= self.settings.rewrite_threshold:
            return None

        await self._delete_original(message)
        if self.settings.vk_enabled:
            await self.vk.send_message(
                message.peer_id,
                "Нейтральная версия сообщения:\n" + rewrite_result.text,
            )
        return rewrite_result.text

    async def _delete_original(self, message: IncomingMessage) -> None:
        if not self.settings.vk_enabled:
            return
        await self.vk.delete_message(
            peer_id=message.peer_id,
            message_id=message.vk_message_id,
            conversation_message_id=message.conversation_message_id,
            delete_for_all=True,
        )
