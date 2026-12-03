"""Таблица analytics.shares - единственная, которую меняет этот сервис."""

from datetime import timedelta

import asyncpg

SHARE_COLUMNS = (
    "share_id, owner_id, token, plan_id, period, include_personal, "
    "expires_at, revoked_at, created_at"
)


async def create_share(
    pool: asyncpg.Pool, owner_id: int, token: str, plan_id: int | None,
    period: str, include_personal: bool, lifetime: timedelta,
) -> asyncpg.Record:
    return await pool.fetchrow(
        f"""
        INSERT INTO analytics.shares
            (owner_id, token, plan_id, period, include_personal, expires_at)
        VALUES ($1, $2, $3, $4, $5, now() + $6::interval)
        RETURNING {SHARE_COLUMNS}
        """,
        owner_id,
        token,
        plan_id,
        period,
        include_personal,
        lifetime,
    )


async def list_active(pool: asyncpg.Pool, owner_id: int) -> list[asyncpg.Record]:
    return await pool.fetch(
        f"""
        SELECT {SHARE_COLUMNS} FROM analytics.shares
        WHERE owner_id = $1 AND revoked_at IS NULL AND expires_at > now()
        ORDER BY created_at DESC, share_id DESC
        """,
        owner_id,
    )


async def get_by_token(pool: asyncpg.Pool, token: str) -> asyncpg.Record | None:
    """Ссылка вместе с признаком, действует ли она."""
    return await pool.fetchrow(
        f"""
        SELECT {SHARE_COLUMNS},
               (revoked_at IS NULL AND expires_at > now()) AS active
        FROM analytics.shares WHERE token = $1
        """,
        token,
    )


async def revoke(pool: asyncpg.Pool, share_id: int, owner_id: int) -> bool:
    result = await pool.execute(
        """
        UPDATE analytics.shares SET revoked_at = now()
        WHERE share_id = $1 AND owner_id = $2 AND revoked_at IS NULL
        """,
        share_id,
        owner_id,
    )
    return result == "UPDATE 1"
