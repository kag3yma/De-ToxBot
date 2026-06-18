from __future__ import annotations

import secrets
from typing import Any

import httpx

from .config import Settings


class VKAPIError(RuntimeError):
    def __init__(self, method: str, payload: dict[str, Any]):
        self.method = method
        self.payload = payload
        super().__init__(f"VK API error in {method}: {payload}")


class VKClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def api(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.settings.vk_group_token:
            raise VKAPIError(method, {"error": "VK_GROUP_TOKEN is not configured"})

        payload = dict(params or {})
        payload.update({"access_token": self.settings.vk_group_token, "v": self.settings.vk_api_version})
        url = self.settings.vk_api_url.rstrip("/") + f"/{method}"

        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(url, data=payload)
            response.raise_for_status()
            data = response.json()

        if "error" in data:
            raise VKAPIError(method, data)
        return data

    async def send_message(self, peer_id: int, message: str, **extra: Any) -> dict[str, Any]:
        params: dict[str, Any] = {
            "peer_id": peer_id,
            "message": message,
            "random_id": extra.pop("random_id", secrets.randbits(31)),
        }
        params.update(extra)
        return await self.api("messages.send", params)

    async def get_message_id_by_cmid(self, peer_id: int, conversation_message_id: int) -> int | None:
        data = await self.api(
            "messages.getByConversationMessageId",
            {
                "peer_id": peer_id,
                "conversation_message_ids": conversation_message_id,
            },
        )
        items = data.get("response", {}).get("items", [])
        if not items:
            return None
        message_id = items[0].get("id")
        return int(message_id) if message_id is not None else None

    async def delete_message(
        self,
        *,
        peer_id: int,
        message_id: int | None = None,
        conversation_message_id: int | None = None,
        delete_for_all: bool = True,
    ) -> dict[str, Any]:
        """Delete a VK message.

        The reliable route is to convert conversation_message_id to message_id first.
        If conversion is not available, the method falls back to cmids + peer_id.
        """
        if message_id:
            return await self.api(
                "messages.delete",
                {
                    "message_ids": message_id,
                    "delete_for_all": int(delete_for_all),
                },
            )

        if conversation_message_id:
            converted_id = await self.get_message_id_by_cmid(peer_id, conversation_message_id)
            if converted_id:
                return await self.api(
                    "messages.delete",
                    {
                        "message_ids": converted_id,
                        "delete_for_all": int(delete_for_all),
                    },
                )
            return await self.api(
                "messages.delete",
                {
                    "peer_id": peer_id,
                    "cmids": conversation_message_id,
                    "delete_for_all": int(delete_for_all),
                },
            )

        raise VKAPIError("messages.delete", {"error": "message_id or conversation_message_id is required"})

    async def get_conversation_members(self, peer_id: int) -> dict[str, Any]:
        return await self.api("messages.getConversationMembers", {"peer_id": peer_id})

    async def remove_chat_user(self, peer_id: int, user_id: int) -> dict[str, Any]:
        if peer_id < 2_000_000_000:
            raise VKAPIError("messages.removeChatUser", {"error": "peer_id does not look like group chat peer_id"})
        chat_id = peer_id - 2_000_000_000
        return await self.api("messages.removeChatUser", {"chat_id": chat_id, "member_id": user_id})
