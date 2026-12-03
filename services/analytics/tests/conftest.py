import time
import uuid
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import asyncpg
import jwt
import pytest

from app.core.config import get_settings
from app.main import create_app

API = "/api/analytics/v1"
ZONE = ZoneInfo("Europe/Kyiv")


def make_token(user_id: int, expires_in: int = 3600) -> str:
    settings = get_settings()
    payload = {"sub": str(user_id), "exp": int(time.time()) + expires_in}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def at(day: str, hour: int = 12) -> datetime:
    """Момент времени в Киеве."""
    return datetime.fromisoformat(day).replace(hour=hour, tzinfo=ZONE)


async def _create_user(conn) -> int:
    # отрицательные telegram_id не пересекаются с id реальных пользователей
    telegram_id = -(1 + uuid.uuid4().int % 10**12)
    return await conn.fetchval(
        "INSERT INTO auth.users (telegram_id, first_name) VALUES ($1, 'Test') "
        "RETURNING user_id",
        telegram_id,
    )


async def _delete_user(conn, user_id: int) -> None:
    # у progress нет внешних ключей на planning, поэтому чистим явно
    plans = "SELECT plan_id FROM planning.plans WHERE owner_id = $1"
    for table in ("completions", "tasks", "goals"):
        await conn.execute(
            f"DELETE FROM progress.{table} WHERE plan_id IN ({plans})", user_id
        )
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


async def add_plan(db, owner: int, title: str = "Plan") -> int:
    return await db.fetchval(
        "INSERT INTO planning.plans (owner_id, title) VALUES ($1, $2) RETURNING plan_id",
        owner,
        title,
    )


@pytest.fixture
async def plan(db, user):
    return await add_plan(db, user)


async def add_session(
    db, plan_id: int, start: datetime, minutes: int = 60, kind: str = "lecture"
) -> int:
    return await db.fetchval(
        """
        INSERT INTO planning.study_sessions
            (plan_id, title, activity_type, start_time, duration_minutes)
        VALUES ($1, 'S', $2::planning.activity_type, $3, $4)
        RETURNING study_session_id
        """,
        plan_id,
        kind,
        start,
        minutes,
    )


async def add_event(db, plan_id: int, day: str, kind: str = "deadline") -> int:
    return await db.fetchval(
        """
        INSERT INTO planning.events (plan_id, title, event_type, event_date)
        VALUES ($1, 'E', $2::planning.event_type, $3) RETURNING event_id
        """,
        plan_id,
        kind,
        date.fromisoformat(day),
    )


async def complete_session(db, plan_id: int, session_id: int, actual: int | None):
    await db.execute(
        """
        INSERT INTO progress.completions
            (plan_id, item_type, item_id, title, item_kind,
             planned_minutes, actual_minutes, scheduled_at)
        VALUES ($1, 'session', $2, 'S', 'lecture', 60, $3, $4)
        """,
        plan_id,
        session_id,
        actual,
        datetime.now(timezone.utc),
    )


async def complete_event(db, plan_id: int, event_id: int, moment: datetime):
    await db.execute(
        """
        INSERT INTO progress.completions
            (plan_id, item_type, item_id, title, item_kind, scheduled_date, completed_at)
        VALUES ($1, 'event', $2, 'E', 'deadline', $3, $4)
        """,
        plan_id,
        event_id,
        moment.date(),
        moment,
    )


async def add_task(
    db, user_id: int, plan_id: int | None = None, *, due: str | None = None,
    done_at: datetime | None = None, minutes: int | None = None,
    session_id: int | None = None,
) -> int:
    task_id = await db.fetchval(
        """
        INSERT INTO progress.tasks
            (plan_id, study_session_id, title, status, due_date,
             actual_minutes, created_by)
        VALUES ($1, $2, 'T', $3::progress.task_status, $4, $5, $6)
        RETURNING task_id
        """,
        plan_id,
        session_id,
        "done" if done_at else "not_started",
        date.fromisoformat(due) if due else None,
        minutes,
        user_id,
    )
    if done_at:
        await db.execute(
            """
            INSERT INTO progress.task_status_history (task_id, new_status, changed_at)
            VALUES ($1, 'done', $2)
            """,
            task_id,
            done_at,
        )
    return task_id


async def statistics(client, headers, **params) -> dict:
    response = await client.get(f"{API}/statistics", params=params, headers=headers)
    assert response.status == 200, await response.text()
    return await response.json()


async def add_goal(
    db, plan_id: int, metric: str, target: float, deadline=None, created_at=None
) -> int:
    return await db.fetchval(
        """
        INSERT INTO progress.goals
            (plan_id, title, metric, target_value, deadline, created_at)
        VALUES ($1, 'G', $2::progress.goal_metric, $3, $4, COALESCE($5, now()))
        RETURNING goal_id
        """,
        plan_id,
        metric,
        target,
        deadline,
        created_at,
    )


async def report(client, headers, name: str, **params) -> dict:
    response = await client.get(f"{API}/{name}", params=params, headers=headers)
    assert response.status == 200, await response.text()
    return await response.json()
