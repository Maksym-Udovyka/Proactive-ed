"""Запись исходящих событий в planning.outbox."""

import json

import asyncpg

PLAN_DELETED = "plan.deleted"
SESSION_DELETED = "session.deleted"
EVENT_DELETED = "event.deleted"


async def add(conn: asyncpg.Connection, event_type: str, payload: dict) -> None:
    """Принимает соединение, а не пул: событие должно попасть в ту же
    транзакцию, что и изменение, о котором оно сообщает.
    """
    await conn.execute(
        "INSERT INTO planning.outbox (event_type, payload) VALUES ($1, $2::jsonb)",
        event_type,
        json.dumps(payload),
    )


async def lock_next_unpublished(conn: asyncpg.Connection) -> asyncpg.Record | None:
    """Самое старое неотправленное событие; строка блокируется до конца транзакции."""
    return await conn.fetchrow(
        """
        SELECT event_id, event_type, payload, created_at FROM planning.outbox
        WHERE published_at IS NULL
        ORDER BY event_id LIMIT 1
        FOR UPDATE SKIP LOCKED
        """
    )


async def mark_published(conn: asyncpg.Connection, event_id: int) -> None:
    await conn.execute(
        "UPDATE planning.outbox SET published_at = now() WHERE event_id = $1",
        event_id,
    )
