"""SQLite persistence for conversations, messages, and tool activity."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ai_agent.core.models import Message
from ai_agent.core.tool_models import ToolTrace

_SCHEMA_VERSION = 2
_DEFAULT_TITLE = "گفتگوی جدید"
_MAX_STORED_RESULT_CHARS = 4000
_MAX_STORED_ARGUMENTS_CHARS = 4000
_REDACTED = "[REDACTED]"
_SECRET_KEY_PATTERN = re.compile(
    r"(?:api[_-]?key|password|passwd|secret|token|access[_-]?token|refresh[_-]?token|"
    r"authorization|client[_-]?secret|private[_-]?key)",
    re.IGNORECASE,
)
_SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"""(?i)(?:\b|_)(password|passwd|secret|token|access[_-]?token|refresh[_-]?token|"""
    r"""api[_-]?key|authorization|client[_-]?secret|private[_-]?key)"""
    r"""(\s*[:=]\s*)(?:Bearer\s+)?(?:"[^"]*"|'[^']*'|[^\s,;]+)"""
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_URL_SECRET_PATTERN = re.compile(
    r"(?i)([?&](?:token|access_token|refresh_token|api_key|key|secret)=)[^&\s]+"
)


def _redact_text(value: str) -> str:
    value = _SECRET_ASSIGNMENT_PATTERN.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{_REDACTED}", value
    )
    value = _BEARER_PATTERN.sub(f"Bearer {_REDACTED}", value)
    return _URL_SECRET_PATTERN.sub(
        lambda match: f"{match.group(1)}{_REDACTED}", value
    )


def _redact_value(value, key: str | None = None):
    if key is not None and _SECRET_KEY_PATTERN.search(key):
        return _REDACTED
    if isinstance(value, dict):
        return {str(item_key): _redact_value(item, str(item_key))
                for item_key, item in value.items()}
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str):
        return _redact_text(value)
    return value


@dataclass(frozen=True, slots=True)
class SessionRecord:
    id: str
    title: str
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class ToolEventRecord:
    id: int
    session_id: str
    call_id: str
    tool_name: str
    arguments_json: str
    result_content: str
    is_error: bool
    elapsed_ms: int
    created_at: str


class SQLiteSessionRepository:
    """Small repository with one short-lived SQLite connection per operation."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path).expanduser()
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > _SCHEMA_VERSION:
                raise RuntimeError(
                    f"Database schema {version} is newer than supported "
                    f"schema {_SCHEMA_VERSION}."
                )
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL
                        REFERENCES sessions(id) ON DELETE CASCADE,
                    sequence INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL CHECK (length(trim(content)) > 0),
                    created_at TEXT NOT NULL,
                    UNIQUE(session_id, sequence)
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_updated
                    ON sessions(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_messages_session_sequence
                    ON messages(session_id, sequence);
                """
            )
            if version < 2:
                connection.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS tool_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT NOT NULL
                            REFERENCES sessions(id) ON DELETE CASCADE,
                        call_id TEXT NOT NULL,
                        tool_name TEXT NOT NULL,
                        arguments_json TEXT NOT NULL,
                        result_content TEXT NOT NULL,
                        is_error INTEGER NOT NULL CHECK (is_error IN (0, 1)),
                        elapsed_ms INTEGER NOT NULL CHECK (elapsed_ms >= 0),
                        created_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_tool_events_session
                        ON tool_events(session_id, id);
                    """
                )
            connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    @staticmethod
    def _session_from_row(row: sqlite3.Row) -> SessionRecord:
        return SessionRecord(
            id=row["id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _tool_event_from_row(row: sqlite3.Row) -> ToolEventRecord:
        return ToolEventRecord(
            id=row["id"],
            session_id=row["session_id"],
            call_id=row["call_id"],
            tool_name=row["tool_name"],
            arguments_json=row["arguments_json"],
            result_content=row["result_content"],
            is_error=bool(row["is_error"]),
            elapsed_ms=row["elapsed_ms"],
            created_at=row["created_at"],
        )

    def create_session(self, title: str = _DEFAULT_TITLE) -> SessionRecord:
        session_id = str(uuid.uuid4())
        now = self._now()
        clean_title = title.strip() or _DEFAULT_TITLE
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO sessions (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, clean_title, now, now),
            )
        return SessionRecord(session_id, clean_title, now, now)

    def list_sessions(self) -> tuple[SessionRecord, ...]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, title, created_at, updated_at
                FROM sessions
                ORDER BY updated_at DESC, created_at DESC, rowid DESC
                """
            ).fetchall()
        return tuple(self._session_from_row(row) for row in rows)

    def get_messages(self, session_id: str) -> tuple[Message, ...]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT role, content
                FROM messages
                WHERE session_id = ?
                ORDER BY sequence ASC
                """,
                (session_id,),
            ).fetchall()
        return tuple(Message(role=row["role"], content=row["content"]) for row in rows)

    def append_turn(
        self,
        session_id: str,
        user_message: Message,
        assistant_message: Message,
    ) -> None:
        """Persist a complete turn atomically, never a partial user-only turn."""
        now = self._now()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            session = connection.execute(
                "SELECT title FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if session is None:
                raise KeyError(f"Unknown conversation session: {session_id}")

            next_sequence = connection.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 FROM messages "
                "WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
            connection.executemany(
                """
                INSERT INTO messages
                    (session_id, sequence, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    (session_id, next_sequence, "user", user_message.content, now),
                    (
                        session_id,
                        next_sequence + 1,
                        "assistant",
                        assistant_message.content,
                        now,
                    ),
                ],
            )
            title = session["title"]
            if title == _DEFAULT_TITLE:
                normalized_prompt = " ".join(user_message.content.split())
                title = normalized_prompt[:48]
                if len(normalized_prompt) > 48:
                    title += "…"
            connection.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, session_id),
            )

    def append_tool_event(self, session_id: str, trace: ToolTrace) -> None:
        """Persist bounded tool metadata and output; never persist provider internals."""
        safe_arguments = _redact_value(trace.call.arguments)
        arguments = json.dumps(
            safe_arguments, ensure_ascii=False, sort_keys=True, default=str
        )
        if len(arguments) > _MAX_STORED_ARGUMENTS_CHARS:
            arguments = arguments[:_MAX_STORED_ARGUMENTS_CHARS] + "…"
        safe_result = _redact_text(trace.result.content)
        result = safe_result[:_MAX_STORED_RESULT_CHARS]
        if len(safe_result) > _MAX_STORED_RESULT_CHARS:
            result += "… [truncated]"
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO tool_events (
                    session_id, call_id, tool_name, arguments_json,
                    result_content, is_error, elapsed_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    trace.call.id,
                    trace.call.name,
                    arguments,
                    result,
                    int(trace.result.is_error),
                    max(0, trace.elapsed_ms),
                    self._now(),
                ),
            )

    def get_tool_events(self, session_id: str) -> tuple[ToolEventRecord, ...]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, session_id, call_id, tool_name, arguments_json,
                       result_content, is_error, elapsed_ms, created_at
                FROM tool_events
                WHERE session_id = ?
                ORDER BY id ASC
                """,
                (session_id,),
            ).fetchall()
        return tuple(self._tool_event_from_row(row) for row in rows)

    def delete_session(self, session_id: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE id = ?", (session_id,)
            )
        return cursor.rowcount > 0
