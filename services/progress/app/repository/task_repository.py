import asyncpg

TASK_COLUMNS = (
    "task_id, plan_id, study_session_id, title, description, status, "
    "due_date, created_by, created_at, updated_at"
)

_UPDATABLE = ("title", "description", "status", "due_date", "study_session_id")


async def _add_history(
    conn: asyncpg.Connection,
    task_id: int,
    old_status: str | None,
    new_status: str,
    user_id: int,
) -> None:
    await conn.execute(
        """
        INSERT INTO progress.task_status_history
            (task_id, old_status, new_status, changed_by)
        VALUES ($1, $2, $3, $4)
        """,
        task_id,
        old_status,
        new_status,
        user_id,
    )


async def create_task(
    pool: asyncpg.Pool, plan_id: int, user_id: int, fields: dict
) -> asyncpg.Record:
    """Создаёт задачу и первую запись истории в одной транзакции."""
    async with pool.acquire() as conn, conn.transaction():
        task = await conn.fetchrow(
            f"""
            INSERT INTO progress.tasks
                (plan_id, study_session_id, title, description,
                 status, due_date, created_by)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            RETURNING {TASK_COLUMNS}
            """,
            plan_id,
            fields.get("study_session_id"),
            fields["title"],
            fields.get("description"),
            fields.get("status", "not_started"),
            fields.get("due_date"),
            user_id,
        )
        await _add_history(conn, task["task_id"], None, task["status"], user_id)
        return task


async def get_task(pool: asyncpg.Pool, task_id: int) -> asyncpg.Record | None:
    return await pool.fetchrow(
        f"""
        SELECT {TASK_COLUMNS} FROM progress.tasks
        WHERE task_id = $1 AND deleted_at IS NULL
        """,
        task_id,
    )


async def list_tasks(
    pool: asyncpg.Pool, plan_ids: list[int]
) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"""
        SELECT {TASK_COLUMNS} FROM progress.tasks
        WHERE plan_id = ANY($1::int[]) AND deleted_at IS NULL
        ORDER BY due_date NULLS LAST, task_id
        """,
        plan_ids,
    )


async def update_task(
    pool: asyncpg.Pool, task_id: int, user_id: int, fields: dict
) -> asyncpg.Record | None:
    """Обновляет переданные поля; смену статуса записывает в историю."""
    columns = [name for name in fields if name in _UPDATABLE]
    if not columns:
        return None
    assignments = ", ".join(
        f"{name} = ${index}" for index, name in enumerate(columns, start=2)
    )
    async with pool.acquire() as conn, conn.transaction():
        # FOR UPDATE: параллельный запрос не изменит статус между чтением и записью.
        old_status = await conn.fetchval(
            """
            SELECT status FROM progress.tasks
            WHERE task_id = $1 AND deleted_at IS NULL
            FOR UPDATE
            """,
            task_id,
        )
        if old_status is None:
            return None
        task = await conn.fetchrow(
            f"""
            UPDATE progress.tasks SET {assignments}
            WHERE task_id = $1
            RETURNING {TASK_COLUMNS}
            """,
            task_id,
            *[fields[name] for name in columns],
        )
        if task["status"] != old_status:
            await _add_history(conn, task_id, old_status, task["status"], user_id)
        return task


async def delete_task(pool: asyncpg.Pool, task_id: int) -> bool:
    """Мягкое удаление: задача и её история остаются в базе."""
    result = await pool.execute(
        """
        UPDATE progress.tasks SET deleted_at = now()
        WHERE task_id = $1 AND deleted_at IS NULL
        """,
        task_id,
    )
    return result == "UPDATE 1"


async def list_status_history(
    pool: asyncpg.Pool,
    plan_id: int,
    limit: int,
    offset: int,
    task_id: int | None = None,
) -> list[asyncpg.Record]:
    """История статусов по плану (включая удалённые задачи) или по одной задаче."""
    return await pool.fetch(
        """
        SELECT h.history_id, h.task_id, t.title, h.old_status, h.new_status,
               h.changed_by, h.changed_at, t.deleted_at
        FROM progress.task_status_history h
        JOIN progress.tasks t ON t.task_id = h.task_id
        WHERE t.plan_id = $1 AND ($4::int IS NULL OR t.task_id = $4)
        ORDER BY h.changed_at DESC, h.history_id DESC
        LIMIT $2 OFFSET $3
        """,
        plan_id,
        limit,
        offset,
        task_id,
    )
