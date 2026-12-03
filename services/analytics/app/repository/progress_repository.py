"""Чтение схемы progress. Только SELECT: менять эти таблицы может лишь progress."""

import asyncpg


async def list_completions(
    pool: asyncpg.Pool, plan_ids: list[int]
) -> list[asyncpg.Record]:
    """Только действующие отметки."""
    return await pool.fetch(
        """
        SELECT item_type, item_id, planned_minutes, actual_minutes, completed_at
        FROM progress.completions
        WHERE plan_id = ANY($1::int[]) AND revoked_at IS NULL
        """,
        plan_ids,
    )


async def list_tasks(
    pool: asyncpg.Pool, plan_ids: list[int], personal_owner: int | None
) -> list[asyncpg.Record]:
    """Задачи планов и, если задан personal_owner, его личные задачи.

    done_at - время последнего перевода в «выполнено» по истории статусов.
    """
    return await pool.fetch(
        """
        SELECT t.task_id, t.plan_id, t.study_session_id, t.title, t.status, t.due_date,
               t.actual_minutes,
               (SELECT max(h.changed_at) FROM progress.task_status_history h
                WHERE h.task_id = t.task_id AND h.new_status = 'done') AS done_at
        FROM progress.tasks t
        WHERE t.deleted_at IS NULL
          AND (t.plan_id = ANY($1::int[])
               OR (t.plan_id IS NULL AND t.created_by = $2))
        """,
        plan_ids,
        personal_owner,
    )


async def list_goals(pool: asyncpg.Pool, plan_ids: list[int]) -> list[asyncpg.Record]:
    return await pool.fetch(
        """
        SELECT goal_id, plan_id, title, metric, target_value, deadline, created_at
        FROM progress.goals
        WHERE plan_id = ANY($1::int[]) AND deleted_at IS NULL
        ORDER BY deadline NULLS LAST, goal_id
        """,
        plan_ids,
    )
