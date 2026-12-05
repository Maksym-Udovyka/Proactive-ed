import asyncpg

# Имя для показа: display_name, иначе first_name.
_NAME_EXPR = "COALESCE(NULLIF(u.display_name, ''), u.first_name)"

_SELECT = f"""
    SELECT c.comment_id, c.plan_id, c.study_session_id, c.event_id,
           c.parent_id, c.author_id, {_NAME_EXPR} AS author_name,
           c.body, c.created_at
"""


async def create_comment(
    pool: asyncpg.Pool,
    plan_id: int,
    author_id: int,
    body: str,
    study_session_id: int | None = None,
    event_id: int | None = None,
    parent_id: int | None = None,
) -> asyncpg.Record:
    """Добавляет комментарий и сразу возвращает его с именем автора.

    То, что занятие, событие и родительский комментарий относятся
    к этому же плану, проверяет сервис.
    """
    return await pool.fetchrow(
        f"""
        WITH inserted AS (
            INSERT INTO planning.comments
                (plan_id, author_id, body, study_session_id, event_id, parent_id)
            VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING *
        )
        {_SELECT}
        FROM inserted c
        JOIN auth.users u ON u.user_id = c.author_id
        """,
        plan_id,
        author_id,
        body,
        study_session_id,
        event_id,
        parent_id,
    )


async def get_comment(pool: asyncpg.Pool, comment_id: int) -> asyncpg.Record | None:
    return await pool.fetchrow(
        f"""
        {_SELECT}
        FROM planning.comments c
        JOIN auth.users u ON u.user_id = c.author_id
        WHERE c.comment_id = $1
        """,
        comment_id,
    )


async def list_comments(
    pool: asyncpg.Pool,
    plan_id: int,
    study_session_id: int | None = None,
    event_id: int | None = None,
) -> list[asyncpg.Record]:
    """Комментарии одного объекта вместе с ответами, старые первыми.

    Без study_session_id и event_id — только комментарии к самому плану.
    """
    return await pool.fetch(
        f"""
        {_SELECT}
        FROM planning.comments c
        JOIN auth.users u ON u.user_id = c.author_id
        WHERE c.plan_id = $1
          AND c.study_session_id IS NOT DISTINCT FROM $2::int
          AND c.event_id IS NOT DISTINCT FROM $3::int
        ORDER BY c.created_at, c.comment_id
        """,
        plan_id,
        study_session_id,
        event_id,
    )


async def delete_comment(pool: asyncpg.Pool, comment_id: int) -> bool:
    """Удаляет комментарий; ответы на него удаляются каскадом."""
    result = await pool.execute(
        "DELETE FROM planning.comments WHERE comment_id = $1",
        comment_id,
    )
    return result == "DELETE 1"
