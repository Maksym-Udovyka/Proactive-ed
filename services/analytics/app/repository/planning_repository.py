"""Чтение схем auth и planning. Только SELECT.

Статистика строится лишь по собственным планам пользователя: планы, где он
viewer или commenter, сюда не попадают.
"""

import asyncpg


async def get_user_timezone(pool: asyncpg.Pool, user_id: int) -> str | None:
    return await pool.fetchval(
        "SELECT timezone FROM auth.users WHERE user_id = $1", user_id
    )


async def list_own_plans(pool: asyncpg.Pool, user_id: int) -> list[asyncpg.Record]:
    return await pool.fetch(
        """
        SELECT plan_id, title FROM planning.plans
        WHERE owner_id = $1 ORDER BY created_at DESC, plan_id DESC
        """,
        user_id,
    )


async def list_sessions(
    pool: asyncpg.Pool, plan_ids: list[int]
) -> list[asyncpg.Record]:
    return await pool.fetch(
        """
        SELECT study_session_id, plan_id, activity_type, start_time, duration_minutes
        FROM planning.study_sessions WHERE plan_id = ANY($1::int[])
        """,
        plan_ids,
    )


async def list_events(pool: asyncpg.Pool, plan_ids: list[int]) -> list[asyncpg.Record]:
    return await pool.fetch(
        """
        SELECT event_id, plan_id, event_type, event_date
        FROM planning.events WHERE plan_id = ANY($1::int[])
        """,
        plan_ids,
    )


async def get_user_name(pool: asyncpg.Pool, user_id: int) -> str | None:
    """Имя, которое видят другие: выбранное пользователем или из Telegram."""
    return await pool.fetchval(
        "SELECT COALESCE(NULLIF(display_name, ''), first_name) "
        "FROM auth.users WHERE user_id = $1",
        user_id,
    )
