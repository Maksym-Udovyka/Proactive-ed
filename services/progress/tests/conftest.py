import os
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import asyncpg
import jwt
import pytest

from app.core.config import get_settings
from app.main import create_app

API = "/api/progress/v1"

# Тесты не должны обращаться к настоящему брокеру
os.environ["RABBITMQ_URL"] = ""


def make_token(user_id: int, expires_in: int = 3600) -> str:
    settings = get_settings()
    payload = {"sub": str(user_id), "exp": int(time.time()) + expires_in}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


async def _create_user(conn: asyncpg.Connection) -> int:
    # отрицательные telegram_id не пересекаются с id реальных пользователей
    telegram_id = -(1 + uuid.uuid4().int % 10**12)
    return await conn.fetchval(
        """
        INSERT INTO auth.users (telegram_id, first_name)
        VALUES ($1, 'Test') RETURNING user_id
        """,
        telegram_id,
    )


async def _delete_user(conn: asyncpg.Connection, user_id: int) -> None:
    # личные задачи не привязаны к плану, а удаление пользователя их не удаляет
    await conn.execute(
        "DELETE FROM progress.tasks WHERE plan_id IS NULL AND created_by = $1", user_id
    )
    await conn.execute("DELETE FROM auth.users WHERE user_id = $1", user_id)


@pytest.fixture
async def db():
    conn = await asyncpg.connect(get_settings().database_url)
    yield conn
    await conn.close()


@pytest.fixture
async def user(db):
    """Тестовый пользователь. После теста удаляется вместе со всеми его данными."""
    user_id = await _create_user(db)
    yield user_id
    await _delete_user(db, user_id)


@pytest.fixture
async def other_user(db):
    user_id = await _create_user(db)
    yield user_id
    await _delete_user(db, user_id)


@pytest.fixture
def auth_headers(user):
    return {"Authorization": f"Bearer {make_token(user)}"}


@pytest.fixture
def other_headers(other_user):
    return {"Authorization": f"Bearer {make_token(other_user)}"}


@pytest.fixture
async def client(aiohttp_client):
    return await aiohttp_client(create_app())


def today(zone: str = "Europe/Kyiv") -> date:
    return datetime.now(ZoneInfo(zone)).date()


async def add_member(db, plan_id: int, user_id: int, role: str = "viewer") -> None:
    await db.execute(
        """
        INSERT INTO planning.plan_members (plan_id, user_id, role)
        VALUES ($1, $2, $3::planning.plan_role)
        """,
        plan_id,
        user_id,
        role,
    )


async def add_session(
    db, plan_id: int, starts_in_hours: float = -2, minutes: int = 60
) -> int:
    """Занятие; по умолчанию уже началось."""
    return await db.fetchval(
        """
        INSERT INTO planning.study_sessions
            (plan_id, title, activity_type, start_time, duration_minutes)
        VALUES ($1, 'Test session', 'lecture', $2, $3)
        RETURNING study_session_id
        """,
        plan_id,
        datetime.now(timezone.utc) + timedelta(hours=starts_in_hours),
        minutes,
    )


async def add_event(
    db, plan_id: int, event_type: str = "exam", event_date: date | None = None
) -> int:
    return await db.fetchval(
        """
        INSERT INTO planning.events (plan_id, title, event_type, event_date)
        VALUES ($1, 'Test event', $2::planning.event_type, $3)
        RETURNING event_id
        """,
        plan_id,
        event_type,
        event_date or today(),
    )


@pytest.fixture
async def plan(db, user):
    """План тестового пользователя.

    У таблиц progress нет внешних ключей на planning, поэтому чистим их явно.
    """
    row = await db.fetchrow(
        """
        INSERT INTO planning.plans (owner_id, title)
        VALUES ($1, 'Test plan') RETURNING plan_id, title
        """,
        user,
    )
    yield dict(row)
    for table in ("completions", "tasks", "goals"):
        await db.execute(f"DELETE FROM progress.{table} WHERE plan_id = $1", row["plan_id"])
    await db.execute("DELETE FROM planning.plans WHERE plan_id = $1", row["plan_id"])
