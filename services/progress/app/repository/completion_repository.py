from datetime import date, datetime

import asyncpg

COMPLETION_COLUMNS = (
    "completion_id, plan_id, item_type, item_id, title, item_kind, "
    "planned_minutes, actual_minutes, scheduled_at, scheduled_date, "
    "completed_by, completed_at, revoked_at"
)


async def create_completion(
    pool: asyncpg.Pool,
    *,
    plan_id: int,
    item_type: str,
    item_id: int,
    title: str,
    item_kind: str,
    completed_by: int,
    planned_minutes: int | None = None,
    actual_minutes: int | None = None,
    scheduled_at: datetime | None = None,
    scheduled_date: date | None = None,
) -> asyncpg.Record | None:
    """Ставит отметку. None, если активная отметка у элемента уже есть."""
    return await pool.fetchrow(
        f"""
        INSERT INTO progress.completions
            (plan_id, item_type, item_id, title, item_kind,
             planned_minutes, scheduled_at, scheduled_date, completed_by,
             actual_minutes)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
        ON CONFLICT (item_type, item_id) WHERE revoked_at IS NULL DO NOTHING
        RETURNING {COMPLETION_COLUMNS}
        """,
        plan_id,
        item_type,
        item_id,
        title,
        item_kind,
        planned_minutes,
        scheduled_at,
        scheduled_date,
        completed_by,
        actual_minutes,
    )


async def revoke_completion(
    pool: asyncpg.Pool, item_type: str, item_id: int
) -> asyncpg.Record | None:
    """Снимает активную отметку (строка остаётся в истории)."""
    return await pool.fetchrow(
        f"""
        UPDATE progress.completions SET revoked_at = now()
        WHERE item_type = $1 AND item_id = $2 AND revoked_at IS NULL
        RETURNING {COMPLETION_COLUMNS}
        """,
        item_type,
        item_id,
    )


async def set_actual_minutes(
    pool: asyncpg.Pool, item_type: str, item_id: int, minutes: int
) -> asyncpg.Record | None:
    """Меняет фактическое время активной отметки."""
    return await pool.fetchrow(
        f"""
        UPDATE progress.completions SET actual_minutes = $3
        WHERE item_type = $1 AND item_id = $2 AND revoked_at IS NULL
        RETURNING {COMPLETION_COLUMNS}
        """,
        item_type,
        item_id,
        minutes,
    )


async def list_active(
    pool: asyncpg.Pool, plan_ids: list[int]
) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"""
        SELECT {COMPLETION_COLUMNS}
        FROM progress.completions
        WHERE plan_id = ANY($1::int[]) AND revoked_at IS NULL
        ORDER BY completed_at, completion_id
        """,
        plan_ids,
    )


async def list_history(
    pool: asyncpg.Pool, plan_id: int, limit: int, offset: int
) -> list[asyncpg.Record]:
    """Все отметки плана, включая снятые и по удалённым элементам."""
    return await pool.fetch(
        f"""
        SELECT {COMPLETION_COLUMNS}
        FROM progress.completions
        WHERE plan_id = $1
        ORDER BY completed_at DESC, completion_id DESC
        LIMIT $2 OFFSET $3
        """,
        plan_id,
        limit,
        offset,
    )
