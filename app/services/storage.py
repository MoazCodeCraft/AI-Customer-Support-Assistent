"""SQLite persistence for conversation history, human escalations, and message feedback."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    """Return ISO-8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


class SupportDatabase:
    """Thread-safe SQLite repository for support conversations, tickets, and feedback."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    contextualized_query TEXT,
                    confidence REAL,
                    confidence_band TEXT,
                    confidence_details TEXT,
                    citations TEXT,
                    provider TEXT,
                    used_fallback INTEGER NOT NULL DEFAULT 0,
                    ticket_id TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS escalations (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    trigger_message_id TEXT,
                    customer_question TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    confidence_band TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'normal',
                    status TEXT NOT NULL DEFAULT 'open',
                    agent_reply TEXT,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT
                );

                CREATE TABLE IF NOT EXISTS feedback (
                    id TEXT PRIMARY KEY,
                    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id) ON DELETE CASCADE,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    rating TEXT NOT NULL CHECK (rating IN ('up', 'down')),
                    reason TEXT,
                    comment TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def create_conversation(self, title: str = "New Support Chat") -> dict[str, Any]:
        conv_id = f"conv_{uuid.uuid4().hex[:10]}"
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO conversations (id, title, status, created_at, updated_at) VALUES (?, ?, 'active', ?, ?)",
                (conv_id, title, now, now),
            )
        return self.get_conversation(conv_id)  # type: ignore[return-value]

    def list_conversations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*,
                       (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
                FROM conversations c
                ORDER BY c.updated_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if not row:
                return None
            msgs = conn.execute(
                """
                SELECT m.*, f.rating AS feedback_rating, f.reason AS feedback_reason, f.comment AS feedback_comment
                FROM messages m
                LEFT JOIN feedback f ON f.message_id = m.id
                WHERE m.conversation_id = ?
                ORDER BY m.created_at ASC
                """,
                (conversation_id,),
            ).fetchall()

        conv = dict(row)
        conv["messages"] = [self._hydrate_message(dict(m)) for m in msgs]
        return conv

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            return cur.rowcount > 0

    def update_conversation(
        self,
        conversation_id: str,
        *,
        title: str | None = None,
        status: str | None = None,
    ) -> None:
        now = utc_now()
        with self._connect() as conn:
            if title is not None and status is not None:
                conn.execute(
                    "UPDATE conversations SET title = ?, status = ?, updated_at = ? WHERE id = ?",
                    (title, status, now, conversation_id),
                )
            elif title is not None:
                conn.execute(
                    "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (title, now, conversation_id),
                )
            elif status is not None:
                conn.execute(
                    "UPDATE conversations SET status = ?, updated_at = ? WHERE id = ?",
                    (status, now, conversation_id),
                )
            else:
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conversation_id),
                )

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        *,
        contextualized_query: str | None = None,
        confidence: float | None = None,
        confidence_band: str | None = None,
        confidence_details: dict[str, Any] | None = None,
        citations: list[dict[str, Any]] | None = None,
        provider: str | None = None,
        used_fallback: bool = False,
        ticket_id: str | None = None,
    ) -> dict[str, Any]:
        msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, role, content, contextualized_query,
                    confidence, confidence_band, confidence_details, citations,
                    provider, used_fallback, ticket_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    conversation_id,
                    role,
                    content,
                    contextualized_query,
                    confidence,
                    confidence_band,
                    json.dumps(confidence_details) if confidence_details is not None else None,
                    json.dumps(citations) if citations is not None else None,
                    provider,
                    1 if used_fallback else 0,
                    ticket_id,
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (msg_id,)).fetchone()
        return self._hydrate_message(dict(row))

    def get_recent_messages(self, conversation_id: str, limit: int = 12) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (conversation_id, limit),
            ).fetchall()
        return [self._hydrate_message(dict(r)) for r in reversed(rows)]

    def create_escalation(
        self,
        conversation_id: str,
        customer_question: str,
        reason: str,
        confidence: float,
        confidence_band: str,
        *,
        trigger_message_id: str | None = None,
        priority: str = "normal",
    ) -> dict[str, Any]:
        ticket_id = f"ESC-{uuid.uuid4().hex[:6].upper()}"
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO escalations (
                    id, conversation_id, trigger_message_id, customer_question,
                    reason, confidence, confidence_band, priority, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    ticket_id,
                    conversation_id,
                    trigger_message_id,
                    customer_question,
                    reason,
                    confidence,
                    confidence_band,
                    priority,
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET status = 'escalated', updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            row = conn.execute("SELECT * FROM escalations WHERE id = ?", (ticket_id,)).fetchone()
        return dict(row)

    def list_escalations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT e.*, c.title AS conversation_title
                FROM escalations e
                JOIN conversations c ON c.id = e.conversation_id
                ORDER BY
                    CASE e.status WHEN 'open' THEN 0 ELSE 1 END,
                    e.created_at DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]

    def resolve_escalation(self, ticket_id: str, agent_reply: str) -> dict[str, Any] | None:
        now = utc_now()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM escalations WHERE id = ?", (ticket_id,)).fetchone()
            if not row:
                return None
            conv_id = row["conversation_id"]
            conn.execute(
                """
                UPDATE escalations
                SET status = 'resolved', agent_reply = ?, resolved_at = ?
                WHERE id = ?
                """,
                (agent_reply, now, ticket_id),
            )
            conn.execute(
                "UPDATE conversations SET status = 'resolved', updated_at = ? WHERE id = ?",
                (now, conv_id),
            )
            updated = conn.execute("SELECT * FROM escalations WHERE id = ?", (ticket_id,)).fetchone()

        # Append the human specialist reply straight into the customer's conversation timeline
        self.add_message(
            conv_id,
            role="human_agent",
            content=agent_reply,
            provider="human-specialist",
            ticket_id=ticket_id,
        )
        return dict(updated)

    def submit_feedback(
        self,
        message_id: str,
        rating: str,
        reason: str | None = None,
        comment: str | None = None,
    ) -> dict[str, Any] | None:
        if rating not in ("up", "down"):
            raise ValueError("rating must be 'up' or 'down'")

        with self._connect() as conn:
            msg = conn.execute("SELECT conversation_id FROM messages WHERE id = ?", (message_id,)).fetchone()
            if not msg:
                return None
            conv_id = msg["conversation_id"]
            fb_id = f"fb_{uuid.uuid4().hex[:10]}"
            now = utc_now()
            conn.execute(
                """
                INSERT INTO feedback (id, message_id, conversation_id, rating, reason, comment, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(message_id) DO UPDATE SET
                    rating = excluded.rating,
                    reason = excluded.reason,
                    comment = excluded.comment,
                    created_at = excluded.created_at
                """,
                (fb_id, message_id, conv_id, rating, reason, comment, now),
            )
            row = conn.execute("SELECT * FROM feedback WHERE message_id = ?", (message_id,)).fetchone()
        return dict(row)

    def get_analytics(self) -> dict[str, Any]:
        """Compute retrieval confidence, escalation, and feedback metrics for continuous improvement."""
        with self._connect() as conn:
            total_convs = conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            total_assistant = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE role = 'assistant'"
            ).fetchone()[0]
            avg_conf = conn.execute(
                "SELECT AVG(confidence) FROM messages WHERE role = 'assistant' AND confidence IS NOT NULL"
            ).fetchone()[0]
            band_rows = conn.execute(
                """
                SELECT confidence_band, COUNT(*) AS cnt
                FROM messages
                WHERE role = 'assistant' AND confidence_band IS NOT NULL
                GROUP BY confidence_band
                """
            ).fetchall()
            esc_open = conn.execute("SELECT COUNT(*) FROM escalations WHERE status = 'open'").fetchone()[0]
            esc_resolved = conn.execute("SELECT COUNT(*) FROM escalations WHERE status = 'resolved'").fetchone()[0]
            fb_up = conn.execute("SELECT COUNT(*) FROM feedback WHERE rating = 'up'").fetchone()[0]
            fb_down = conn.execute("SELECT COUNT(*) FROM feedback WHERE rating = 'down'").fetchone()[0]
            down_items = conn.execute(
                """
                SELECT f.rating, f.reason, f.comment, f.created_at,
                       m.content AS assistant_reply, m.confidence, m.confidence_band,
                       (
                           SELECT u.content FROM messages u
                           WHERE u.conversation_id = m.conversation_id
                             AND u.role = 'user'
                             AND u.created_at <= m.created_at
                           ORDER BY u.created_at DESC
                           LIMIT 1
                       ) AS user_question
                FROM feedback f
                JOIN messages m ON m.id = f.message_id
                WHERE f.rating = 'down'
                ORDER BY f.created_at DESC
                LIMIT 10
                """
            ).fetchall()

        total_fb = fb_up + fb_down
        satisfaction = round((fb_up / total_fb) * 100, 1) if total_fb else None
        return {
            "total_conversations": total_convs,
            "total_assistant_turns": total_assistant,
            "average_confidence": round(float(avg_conf), 4) if avg_conf is not None else 0.0,
            "confidence_bands": {r["confidence_band"]: r["cnt"] for r in band_rows},
            "escalations_open": esc_open,
            "escalations_resolved": esc_resolved,
            "feedback_up": fb_up,
            "feedback_down": fb_down,
            "satisfaction_rate_pct": satisfaction,
            "negative_feedback_items": [dict(r) for r in down_items],
        }

    @staticmethod
    def _hydrate_message(row: dict[str, Any]) -> dict[str, Any]:
        for json_col in ("confidence_details", "citations"):
            raw = row.get(json_col)
            if isinstance(raw, str):
                try:
                    row[json_col] = json.loads(raw)
                except json.JSONDecodeError:
                    row[json_col] = None
        row["used_fallback"] = bool(row.get("used_fallback"))
        return row
