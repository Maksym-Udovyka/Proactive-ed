from datetime import datetime

import asyncpg

from app.core import insights, statistics
from app.core.errors import NotFoundError, ValidationError
from app.core.periods import get_zone, parse_period
from app.domain.models import DEFAULT_WEEKS, MAX_WEEKS
from app.repository import planning_repository, progress_repository

MAX_ID = 2_147_483_647  # предел INT в PostgreSQL


def _plan_id(value: str | None) -> int | None:
    if value is None:
        return None
    if not (value.isascii() and value.isdigit()) or not 1 <= int(value) <= MAX_ID:
        raise ValidationError("plan_id must be a positive integer")
    return int(value)


def _weeks(value: str | None) -> int:
    if value is None:
        return DEFAULT_WEEKS
    if not (value.isascii() and value.isdigit()) or not 1 <= int(value) <= MAX_WEEKS:
        raise ValidationError(f"weeks must be between 1 and {MAX_WEEKS}")
    return int(value)


async def user_zone(pool: asyncpg.Pool, user_id: int):
    """Часовой пояс пользователя."""
    name = await planning_repository.get_user_timezone(pool, user_id)
    if name is None:
        raise NotFoundError("User not found")
    return get_zone(name)


async def load_data(
    pool: asyncpg.Pool, user_id: int, plan_id: int | None, personal: bool = True
):
    """Свои планы и данные по ним. С фильтром по плану личные задачи не берутся."""
    plans = await planning_repository.list_own_plans(pool, user_id)
    if plan_id is not None:
        plans = [plan for plan in plans if plan["plan_id"] == plan_id]
        if not plans:
            raise NotFoundError("Plan not found")
    ids = [plan["plan_id"] for plan in plans]
    data = statistics.Data(
        sessions=await planning_repository.list_sessions(pool, ids),
        events=await planning_repository.list_events(pool, ids),
        completions=await progress_repository.list_completions(pool, ids),
        tasks=await progress_repository.list_tasks(
            pool, ids, user_id if personal and plan_id is None else None
        ),
    )
    return plans, data


def period_info(period, zone) -> dict:
    return {
        "type": period.type.value,
        "from": period.start and period.start.isoformat(),
        "to": period.end and period.end.isoformat(),
        "timezone": zone.key,
    }


async def get_statistics(pool: asyncpg.Pool, user_id: int, query) -> dict:
    zone = await user_zone(pool, user_id)
    period = parse_period(query, zone)
    plan_id = _plan_id(query.get("plan_id"))
    plans, data = await load_data(pool, user_id, plan_id)
    return {
        "period": period_info(period, zone),
        "plan_id": plan_id,
        "time": statistics.time_statistics(data, plans, period, zone),
        "execution": statistics.execution_statistics(data, period, zone),
        "deadlines": statistics.deadline_statistics(
            data, period, zone, datetime.now(zone).date()
        ),
    }


async def get_dynamics(pool: asyncpg.Pool, user_id: int, query) -> dict:
    zone = await user_zone(pool, user_id)
    weeks = _weeks(query.get("weeks"))
    plan_id = _plan_id(query.get("plan_id"))
    _, data = await load_data(pool, user_id, plan_id)
    today = datetime.now(zone).date()
    series = insights.weekly_series(data, zone, today, weeks)
    return {
        "plan_id": plan_id,
        "weeks": series,
        "change": insights.last_change(data, zone, today),
        "streaks": insights.streaks(data, zone, today),
    }


async def get_insights(pool: asyncpg.Pool, user_id: int, query) -> dict:
    zone = await user_zone(pool, user_id)
    period = parse_period(query, zone)
    plan_id = _plan_id(query.get("plan_id"))
    plans, data = await load_data(pool, user_id, plan_id)
    goals = await progress_repository.list_goals(
        pool, [plan["plan_id"] for plan in plans]
    )
    now = datetime.now(zone)
    goal_results = insights.goal_pace(data, goals, plans, zone, now.date())
    problems = insights.problem_areas(data, plans, period, zone, now)
    return {
        "plan_id": plan_id,
        "goals": goal_results,
        "problems": problems,
        "recommendations": insights.recommendations(
            data, plans, goal_results, problems, zone, now.date()
        ),
    }
