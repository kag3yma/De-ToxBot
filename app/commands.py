from __future__ import annotations

import re
from typing import Any

from .config import Settings
from .database import Database
from .vk_client import VKClient


class CommandService:
    def __init__(self, settings: Settings, db: Database, vk: VKClient):
        self.settings = settings
        self.db = db
        self.vk = vk

    def is_admin(self, user_id: int) -> bool:
        if user_id in self.settings.allowed_user_ids:
            return True
        return self.db.get_user_role(user_id) == self.settings.admin_role_name

    async def handle(self, *, peer_id: int, user_id: int, text: str) -> bool:
        command = text.strip()
        if not command.startswith("/"):
            return False

        if command.startswith("/members"):
            await self._members(peer_id=peer_id, user_id=user_id)
            return True

        if command.startswith("/kick"):
            await self._kick(peer_id=peer_id, user_id=user_id, command=command)
            return True

        if command.startswith("/stats"):
            await self._stats(peer_id=peer_id, user_id=user_id)
            return True

        return False

    async def _reply(self, peer_id: int, message: str) -> None:
        if self.settings.vk_enabled:
            await self.vk.send_message(peer_id, message)

    async def _members(self, *, peer_id: int, user_id: int) -> None:
        if not self.is_admin(user_id):
            await self._reply(peer_id, "Недостаточно прав для команды /members.")
            return
        if not self.settings.vk_enabled:
            await self._reply(peer_id, "VK actions disabled.")
            return

        data = await self.vk.get_conversation_members(peer_id)
        response: dict[str, Any] = data.get("response", {})
        profiles = {int(p.get("id")): p for p in response.get("profiles", []) if p.get("id") is not None}
        lines = ["Участники беседы:"]
        for item in response.get("items", []):
            member_id = int(item.get("member_id", 0))
            profile = profiles.get(member_id, {})
            name = f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip()
            lines.append(name or "без имени")
        await self._reply(peer_id, "\n".join(lines[:80]))

    async def _kick(self, *, peer_id: int, user_id: int, command: str) -> None:
        if not self.is_admin(user_id):
            await self._reply(peer_id, "Недостаточно прав для команды /kick.")
            return
        match = re.search(r"/kick\s+(-?\d+)", command)
        if not match:
            await self._reply(peer_id, "Формат команды: /kick <user_id>.")
            return
        target_id = int(match.group(1))
        if self.settings.vk_enabled:
            await self.vk.remove_chat_user(peer_id, target_id)
            await self._reply(peer_id, f"Пользователь {target_id} удалён из беседы.")

    async def _stats(self, *, peer_id: int, user_id: int) -> None:
        if not self.is_admin(user_id):
            await self._reply(peer_id, "Недостаточно прав для команды /stats.")
            return
        stats = self.db.stats()
        await self._reply(
            peer_id,
            "Статистика DeTox Bot:\n"
            f"сообщения: {stats['messages']}\n"
            f"решения: {stats['decisions']}\n"
            f"ошибки: {stats['errors']}",
        )
