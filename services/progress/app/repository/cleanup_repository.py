"""Изменения данных progress после удалений в planning.

Обе операции идемпотентны: повторный вызов ничего не меняет.
Отметки о выполнении и история статусов не затрагиваются.
"""

import asyncpg


async def delete_plan_data(pool: asyncpg.Pool, plan_id: int) -> tuple[int, int]:
    """Мягко удаляет задачи и цели плана. Возвращает, сколько тех и других."""
    async with pool.acquire() as conn, conn.transaction():
        tasks = await conn.fetch(
            "UPDATE progress.tasks SET deleted_at = now() "
            "WHERE plan_id = $1 AND deleted_at IS NULL RETURNING task_id",
            plan_id,
        )
        goals = await conn.fetch(
            "UPDATE progress.goals SET deleted_at = now() "
            "WHERE plan_id = $1 AND deleted_at IS NULL RETURNING goal_id",
            plan_id,
        )
    return len(tasks), len(goals)


async def unlink_session(pool: asyncpg.Pool, plan_id: int, session_id: int) -> int:
    """Убирает у задач связь с удалённым занятием."""
    rows = await pool.fetch(
        "UPDATE progress.tasks SET study_session_id = NULL "
        "WHERE plan_id = $1 AND study_session_id = $2 AND deleted_at IS NULL "
        "RETURNING task_id",
        plan_id,
        session_id,
    )
    return len(rows)
