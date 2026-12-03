from decimal import Decimal

import asyncpg

GOAL_COLUMNS = (
    "goal_id, plan_id, title, metric, target_value, deadline, created_at, updated_at"
)

_UPDATABLE = ("title", "metric", "target_value", "deadline")


async def create_goal(
    pool: asyncpg.Pool, plan_id: int, fields: dict
) -> asyncpg.Record:
    return await pool.fetchrow(
        f"""
        INSERT INTO progress.goals (plan_id, title, metric, target_value, deadline)
        VALUES ($1, $2, $3, $4, $5)
        RETURNING {GOAL_COLUMNS}
        """,
        plan_id,
        fields["title"],
        fields["metric"],
        Decimal(str(fields["target_value"])),
        fields.get("deadline"),
    )


async def get_goal(pool: asyncpg.Pool, goal_id: int) -> asyncpg.Record | None:
    return await pool.fetchrow(
        f"""
        SELECT {GOAL_COLUMNS} FROM progress.goals
        WHERE goal_id = $1 AND deleted_at IS NULL
        """,
        goal_id,
    )


async def list_goals(pool: asyncpg.Pool, plan_id: int) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"""
        SELECT {GOAL_COLUMNS} FROM progress.goals
        WHERE plan_id = $1 AND deleted_at IS NULL
        ORDER BY deadline NULLS LAST, goal_id
        """,
        plan_id,
    )


async def update_goal(
    pool: asyncpg.Pool, goal_id: int, fields: dict
) -> asyncpg.Record | None:
    columns = [name for name in fields if name in _UPDATABLE]
    if not columns:
        return None
    values = [
        Decimal(str(fields[name])) if name == "target_value" else fields[name]
        for name in columns
    ]
    assignments = ", ".join(
        f"{name} = ${index}" for index, name in enumerate(columns, start=2)
    )
    return await pool.fetchrow(
        f"""
        UPDATE progress.goals SET {assignments}
        WHERE goal_id = $1 AND deleted_at IS NULL
        RETURNING {GOAL_COLUMNS}
        """,
        goal_id,
        *values,
    )


async def delete_goal(pool: asyncpg.Pool, goal_id: int) -> bool:
    result = await pool.execute(
        """
        UPDATE progress.goals SET deleted_at = now()
        WHERE goal_id = $1 AND deleted_at IS NULL
        """,
        goal_id,
    )
    return result == "UPDATE 1"
