"""Чтение данных схемы planning. Только SELECT: менять эти таблицы может лишь planning.

Все обращения progress к planning собраны здесь, чтобы при переходе
на брокер сообщений менять в основном этот модуль.
"""

import asyncpg

_PLAN_SELECT = """
    SELECT p.plan_id, p.owner_id, p.title,
           CASE WHEN p.owner_id = $1 THEN 'owner' ELSE m.role::text END AS role,
           u.timezone AS owner_timezone
    FROM planning.plans p
    JOIN auth.users u ON u.user_id = p.owner_id
    LEFT JOIN planning.plan_members m
        ON m.plan_id = p.plan_id AND m.user_id = $1
    WHERE (p.owner_id = $1 OR m.user_id IS NOT NULL)
"""

_SESSION_COLUMNS = (
    "study_session_id, plan_id, title, activity_type, start_time, duration_minutes"
)

_EVENT_COLUMNS = "event_id, plan_id, title, event_type, event_date"


async def get_plan(
    pool: asyncpg.Pool, plan_id: int, user_id: int
) -> asyncpg.Record | None:
    """План, если пользователь его владелец или участник. Иначе None."""
    return await pool.fetchrow(f"{_PLAN_SELECT} AND p.plan_id = $2", user_id, plan_id)


async def list_plans(pool: asyncpg.Pool, user_id: int) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"{_PLAN_SELECT} ORDER BY p.created_at DESC, p.plan_id DESC", user_id
    )


async def get_session(
    pool: asyncpg.Pool, session_id: int
) -> asyncpg.Record | None:
    return await pool.fetchrow(
        f"SELECT {_SESSION_COLUMNS} FROM planning.study_sessions "
        "WHERE study_session_id = $1",
        session_id,
    )


async def list_sessions(
    pool: asyncpg.Pool, plan_ids: list[int]
) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"SELECT {_SESSION_COLUMNS} FROM planning.study_sessions "
        "WHERE plan_id = ANY($1::int[]) ORDER BY start_time, study_session_id",
        plan_ids,
    )


async def get_event(pool: asyncpg.Pool, event_id: int) -> asyncpg.Record | None:
    return await pool.fetchrow(
        f"SELECT {_EVENT_COLUMNS} FROM planning.events WHERE event_id = $1",
        event_id,
    )


async def list_events(
    pool: asyncpg.Pool, plan_ids: list[int]
) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"SELECT {_EVENT_COLUMNS} FROM planning.events "
        "WHERE plan_id = ANY($1::int[]) ORDER BY event_date, event_id",
        plan_ids,
    )
