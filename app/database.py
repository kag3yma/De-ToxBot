from __future__ import annotations

import json
import sqlite3
import threading
import traceback as tb
from pathlib import Path
from typing import Any

from .config import Settings


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = settings.database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def initialize(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS chats (
                    peer_id INTEGER PRIMARY KEY,
                    title TEXT,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    role TEXT NOT NULL DEFAULT 'user',
                    warnings_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    vk_message_id INTEGER,
                    conversation_message_id INTEGER,
                    peer_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    raw_event_json TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(peer_id) REFERENCES chats(peer_id) ON DELETE CASCADE,
                    FOREIGN KEY(user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS moderation_decisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_row_id INTEGER,
                    peer_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    toxicity_score REAL NOT NULL,
                    reason TEXT NOT NULL,
                    matched_terms_json TEXT,
                    rewritten_text TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(message_row_id) REFERENCES messages(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS errors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT,
                    peer_id INTEGER,
                    user_id INTEGER,
                    error_type TEXT NOT NULL,
                    error_message TEXT NOT NULL,
                    traceback TEXT,
                    raw_event_json TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS processed_events (
                    event_id TEXT PRIMARY KEY,
                    event_type TEXT,
                    processed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_messages_peer_created ON messages(peer_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_decisions_action_created ON moderation_decisions(action, created_at);
                CREATE INDEX IF NOT EXISTS idx_errors_created ON errors(created_at);
                """
            )

    def ensure_chat(self, peer_id: int, title: str | None = None) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chats(peer_id, title) VALUES(?, ?)
                ON CONFLICT(peer_id) DO UPDATE SET
                    title = COALESCE(excluded.title, chats.title),
                    updated_at = CURRENT_TIMESTAMP
                """,
                (peer_id, title),
            )

    def ensure_user(self, user_id: int, role: str = "user") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users(user_id, role) VALUES(?, ?)
                ON CONFLICT(user_id) DO UPDATE SET updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, role),
            )

    def set_user_role(self, user_id: int, role: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users(user_id, role) VALUES(?, ?)
                ON CONFLICT(user_id) DO UPDATE SET role = excluded.role, updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, role),
            )

    def get_user_role(self, user_id: int) -> str:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT role FROM users WHERE user_id = ?", (user_id,)).fetchone()
            return row["role"] if row else "user"

    def increment_warning(self, user_id: int) -> int:
        self.ensure_user(user_id)
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE users SET warnings_count = warnings_count + 1, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
                (user_id,),
            )
            row = conn.execute("SELECT warnings_count FROM users WHERE user_id = ?", (user_id,)).fetchone()
            return int(row["warnings_count"])

    def insert_message(
        self,
        *,
        peer_id: int,
        user_id: int,
        text: str,
        vk_message_id: int | None,
        conversation_message_id: int | None,
        raw_event: dict[str, Any] | None,
    ) -> int:
        self.ensure_chat(peer_id)
        self.ensure_user(user_id)
        raw_json = json.dumps(raw_event or {}, ensure_ascii=False)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages(vk_message_id, conversation_message_id, peer_id, user_id, text, raw_event_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (vk_message_id, conversation_message_id, peer_id, user_id, text, raw_json),
            )
            return int(cur.lastrowid)

    def insert_decision(
        self,
        *,
        message_row_id: int | None,
        peer_id: int,
        user_id: int,
        action: str,
        toxicity_score: float,
        reason: str,
        matched_terms: list[str] | None = None,
        rewritten_text: str | None = None,
    ) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO moderation_decisions(
                    message_row_id, peer_id, user_id, action, toxicity_score,
                    reason, matched_terms_json, rewritten_text
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message_row_id,
                    peer_id,
                    user_id,
                    action,
                    toxicity_score,
                    reason,
                    json.dumps(matched_terms or [], ensure_ascii=False),
                    rewritten_text,
                ),
            )
            return int(cur.lastrowid)

    def insert_error(
        self,
        *,
        event_id: str | None,
        peer_id: int | None,
        user_id: int | None,
        error: BaseException | str,
        raw_event: dict[str, Any] | None = None,
    ) -> None:
        if isinstance(error, BaseException):
            error_type = type(error).__name__
            error_message = str(error)
            trace = "".join(tb.format_exception(type(error), error, error.__traceback__))
        else:
            error_type = "Error"
            error_message = str(error)
            trace = ""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO errors(event_id, peer_id, user_id, error_type, error_message, traceback, raw_event_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, peer_id, user_id, error_type, error_message, trace, json.dumps(raw_event or {}, ensure_ascii=False)),
            )

    def is_event_processed(self, event_id: str | None) -> bool:
        if not event_id:
            return False
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM processed_events WHERE event_id = ?", (event_id,)).fetchone()
            return bool(row)

    def mark_event_processed(self, event_id: str | None, event_type: str | None = None) -> None:
        if not event_id:
            return
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO processed_events(event_id, event_type) VALUES (?, ?)",
                (event_id, event_type),
            )

    def stats(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            return {
                "messages": int(conn.execute("SELECT COUNT(*) AS c FROM messages").fetchone()["c"]),
                "decisions": int(conn.execute("SELECT COUNT(*) AS c FROM moderation_decisions").fetchone()["c"]),
                "errors": int(conn.execute("SELECT COUNT(*) AS c FROM errors").fetchone()["c"]),
                "users": int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]),
                "chats": int(conn.execute("SELECT COUNT(*) AS c FROM chats").fetchone()["c"]),
            }

    def export_decisions(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT m.text, d.action, d.toxicity_score, d.reason, d.rewritten_text, d.created_at
                FROM moderation_decisions d
                LEFT JOIN messages m ON m.id = d.message_row_id
                ORDER BY d.created_at DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]
