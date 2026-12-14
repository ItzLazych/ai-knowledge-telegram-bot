from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Self

import aiosqlite


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: str
    content: str
    created_at: str


@dataclass(frozen=True, slots=True)
class BotStats:
    total_users: int
    total_questions: int
    total_manager_requests: int


class BotRepository:
    """Async SQLite storage for users, dialogue history, and manager handoff requests."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = str(db_path)
        self._conn: aiosqlite.Connection | None = None

    async def __aenter__(self) -> Self:
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def connect(self) -> None:
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS manager_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                contact TEXT NOT NULL,
                question TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_messages_user ON messages (user_id, id DESC);
            """
        )
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def _c(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("BotRepository не подключён.")
        return self._conn

    async def upsert_user(self, user_id: int, username: str | None, full_name: str) -> None:
        await self._c.execute(
            """
            INSERT INTO users (user_id, username, full_name, last_seen_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name,
                last_seen_at = excluded.last_seen_at
            """,
            (user_id, username, full_name, _now()),
        )
        await self._c.commit()

    async def add_message(self, user_id: int, role: str, content: str) -> None:
        await self._c.execute(
            "INSERT INTO messages (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (user_id, role, content, _now()),
        )
        await self._c.commit()

    async def get_recent_messages(self, user_id: int, limit: int = 8) -> list[ChatMessage]:
        cur = await self._c.execute(
            "SELECT role, content, created_at FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = list(reversed(await cur.fetchall()))
        return [ChatMessage(r["role"], r["content"], r["created_at"]) for r in rows]

    async def clear_history(self, user_id: int) -> None:
        await self._c.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
        await self._c.commit()

    async def create_manager_request(
        self,
        *,
        user_id: int,
        username: str | None,
        contact: str,
        question: str,
    ) -> int:
        cur = await self._c.execute(
            """
            INSERT INTO manager_requests (user_id, username, contact, question, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, username, contact, question, _now()),
        )
        await self._c.commit()
        return int(cur.lastrowid)

    async def get_stats(self) -> BotStats:
        u_cnt = int((await (await self._c.execute("SELECT COUNT(*) AS c FROM users")).fetchone())["c"])
        q_cnt = int(
            (await (await self._c.execute("SELECT COUNT(*) AS c FROM messages WHERE role = 'user'")).fetchone())["c"]
        )
        r_cnt = int((await (await self._c.execute("SELECT COUNT(*) AS c FROM manager_requests")).fetchone())["c"])
        return BotStats(total_users=u_cnt, total_questions=q_cnt, total_manager_requests=r_cnt)
