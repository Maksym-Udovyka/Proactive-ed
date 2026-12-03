"""Ссылки на свою статистику.

Токен - случайная строка в ссылке. Открыть её может любой вошедший пользователь,
но видит он только цифры: без названий задач, без личных задач (если владелец
их не включил) и только пока ссылка не отозвана и не просрочена.
"""

import secrets
from datetime import datetime

import asyncpg

from app.core import insights, service, statistics
from app.core.errors import GoneError, NotFoundError, ValidationError
from app.core.periods import parse_period
from app.domain.models import (
    DEFAULT_WEEKS, SHARE_LIFETIME, SHARE_PERIODS, SHARE_TOKEN_BYTES, PeriodType,
)
from app.repository import planning_repository, progress_repository, share_repository

# Только эти поля цели видит получатель
_SHARED_GOAL_FIELDS = (
    "plan_title", "metric", "target_value", "current_value", "percent",
    "deadline", "state",
)


def _serialize(share) -> dict:
    return {
        "share_id": share["share_id"],
        "token": share["token"],
        "plan_id": share["plan_id"],
        "period": share["period"],
        "include_personal": share["include_personal"],
        "expires_at": share["expires_at"].isoformat(),
        "created_at": share["created_at"].isoformat(),
    }


def _parse(data) -> tuple:
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object")
    plan_id = data.get("plan_id")
    if plan_id is not None:
        if type(plan_id) is not int or not 1 <= plan_id <= service.MAX_ID:
            raise ValidationError("plan_id must be a positive integer or null")
    period = data.get("period", PeriodType.WEEK.value)
    if period not in SHARE_PERIODS:
        raise ValidationError(f"period must be one of: {', '.join(SHARE_PERIODS)}")
    include_personal = data.get("include_personal", False)
    if not isinstance(include_personal, bool):
        raise ValidationError("include_personal must be true or false")
    if include_personal and plan_id is not None:
        raise ValidationError("Personal tasks cannot be shared with a single plan")
    return plan_id, period, include_personal


async def create_share(pool: asyncpg.Pool, user_id: int, data) -> dict:
    plan_id, period, include_personal = _parse(data)
    if plan_id is not None:
        plans = await planning_repository.list_own_plans(pool, user_id)
        if all(plan["plan_id"] != plan_id for plan in plans):
            raise NotFoundError("Plan not found")
    share = await share_repository.create_share(
        pool, user_id, secrets.token_urlsafe(SHARE_TOKEN_BYTES), plan_id,
        period, include_personal, SHARE_LIFETIME,
    )
    return _serialize(share)


async def list_shares(pool: asyncpg.Pool, user_id: int) -> list[dict]:
    return [_serialize(r) for r in await share_repository.list_active(pool, user_id)]


async def revoke_share(pool: asyncpg.Pool, user_id: int, share_id: int) -> None:
    if share_id > service.MAX_ID or not await share_repository.revoke(
        pool, share_id, user_id
    ):
        raise NotFoundError("Share not found")


async def get_shared(pool: asyncpg.Pool, token: str) -> dict:
    """Статистика владельца ссылки, посчитанная на текущий момент."""
    share = await share_repository.get_by_token(pool, token)
    if share is None:
        raise NotFoundError("Share not found")
    if not share["active"]:
        raise GoneError("This link is no longer active")

    owner_id, plan_id = share["owner_id"], share["plan_id"]
    zone = await service.user_zone(pool, owner_id)
    period = parse_period({"period": share["period"]}, zone)
    plans, data = await service.load_data(
        pool, owner_id, plan_id, share["include_personal"]
    )
    goals = await progress_repository.list_goals(
        pool, [plan["plan_id"] for plan in plans]
    )
    today = datetime.now(zone).date()
    time = statistics.time_statistics(data, plans, period, zone)
    if not share["include_personal"]:
        del time["personal_task_minutes"]
    return {
        "owner_name": await planning_repository.get_user_name(pool, owner_id),
        "plan_title": plans[0]["title"] if plan_id is not None else None,
        "include_personal": share["include_personal"],
        "expires_at": share["expires_at"].isoformat(),
        "period": service.period_info(period, zone),
        "time": time,
        "execution": statistics.execution_statistics(data, period, zone),
        "deadlines": statistics.deadline_statistics(data, period, zone, today),
        "weeks": insights.weekly_series(data, zone, today, DEFAULT_WEEKS),
        "streaks": insights.streaks(data, zone, today),
        "goals": [
            {key: goal[key] for key in _SHARED_GOAL_FIELDS}
            for goal in insights.goal_pace(data, goals, plans, zone, today)
        ],
    }
