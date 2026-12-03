import math
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import asyncpg

from app.domain.models import (
    ACTUAL_MINUTES_MAX,
    DATE_LOCKED_EVENT_TYPES,
    DEFAULT_TIMEZONE,
    DESCRIPTION_MAX_LENGTH,
    OWNER_ROLE,
    TARGET_VALUE_MAX,
    TITLE_MAX_LENGTH,
    GoalMetric,
    ItemType,
    TaskStatus,
    serialize,
)
from app.repository import (
    completion_repository,
    goal_repository,
    planning_repository,
    task_repository,
)

DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_ID = 2_147_483_647  # предел INT в PostgreSQL


# ---------- ошибки (routes превратит их в HTTP-ответы) ----------

class ServiceError(Exception):
    status = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class ValidationError(ServiceError):
    status = 400


class ForbiddenError(ServiceError):
    status = 403


class NotFoundError(ServiceError):
    status = 404


class ConflictError(ServiceError):
    status = 409


# ---------- валидаторы полей ----------

def _title(value):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("title must be a non-empty string")
    value = value.strip()
    if len(value) > TITLE_MAX_LENGTH:
        raise ValidationError(f"title must be at most {TITLE_MAX_LENGTH} characters")
    return value


def _description(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("description must be a string or null")
    value = value.strip()
    if len(value) > DESCRIPTION_MAX_LENGTH:
        raise ValidationError(
            f"description must be at most {DESCRIPTION_MAX_LENGTH} characters"
        )
    return value or None


def _choice(name: str, enum):
    allowed = [item.value for item in enum]

    def validator(value):
        if value not in allowed:
            raise ValidationError(f"{name} must be one of: {', '.join(allowed)}")
        return value

    return validator


def _optional_date(name: str):
    def validator(value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValidationError(f"{name} must be a string in YYYY-MM-DD format")
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValidationError(f"{name} must be a valid date in YYYY-MM-DD format")

    return validator


def _study_session_id(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("study_session_id must be an integer or null")
    if not 1 <= value <= MAX_ID:
        raise ValidationError("study_session_id is out of range")
    return value


def _actual_minutes(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError("actual_minutes must be an integer or null")
    if not 1 <= value <= ACTUAL_MINUTES_MAX:
        raise ValidationError(
            f"actual_minutes must be between 1 and {ACTUAL_MINUTES_MAX}"
        )
    return value


def _target_value(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError("target_value must be a number")
    if not 0.01 <= value <= TARGET_VALUE_MAX or not math.isfinite(value):
        raise ValidationError(
            f"target_value must be between 0.01 and {TARGET_VALUE_MAX}"
        )
    return round(value, 2)


_TASK_FIELDS = {
    "title": _title,
    "description": _description,
    "status": _choice("status", TaskStatus),
    "due_date": _optional_date("due_date"),
    "study_session_id": _study_session_id,
    "actual_minutes": _actual_minutes,
}
_COMPLETION_FIELDS = {"actual_minutes": _actual_minutes}
_GOAL_FIELDS = {
    "title": _title,
    "metric": _choice("metric", GoalMetric),
    "target_value": _target_value,
    "deadline": _optional_date("deadline"),
}


def _parse(data, validators: dict, required: tuple, partial: bool) -> dict:
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object")
    result = {}
    for name, validator in validators.items():
        if name in data:
            result[name] = validator(data[name])
        elif not partial and name in required:
            raise ValidationError(f"{name} is required")
    if partial and not result:
        raise ValidationError("No fields to update")
    return result


def parse_pagination(limit, offset) -> tuple[int, int]:
    try:
        limit = int(limit) if limit is not None else DEFAULT_LIMIT
        offset = int(offset) if offset is not None else 0
    except ValueError:
        raise ValidationError("limit and offset must be integers")
    if not 1 <= limit <= MAX_LIMIT:
        raise ValidationError(f"limit must be between 1 and {MAX_LIMIT}")
    if not 0 <= offset <= MAX_ID:
        raise ValidationError(f"offset must be between 0 and {MAX_ID}")
    return limit, offset


# ---------- доступ ----------

async def _get_plan_or_404(pool, plan_id: int, user_id: int):
    plan = await planning_repository.get_plan(pool, plan_id, user_id)
    if plan is None:
        raise NotFoundError("Plan not found")
    return plan


def _require_owner(plan) -> None:
    if plan["role"] != OWNER_ROLE:
        raise ForbiddenError("Only the plan owner can change progress")


# Личная задача (без плана): её автор имеет над ней права владельца.
_PERSONAL = {"plan_id": None, "role": OWNER_ROLE}


def _today(plan) -> date:
    """Сегодняшняя дата в часовом поясе владельца плана."""
    try:
        zone = ZoneInfo(plan["owner_timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo(DEFAULT_TIMEZONE)
    return datetime.now(zone).date()


# ---------- отметки о выполнении ----------

async def _load_item(pool, user_id: int, item_type: ItemType, item_id: int):
    """Занятие или событие вместе с планом, к которому у пользователя есть доступ."""
    if item_type is ItemType.SESSION:
        item, name = await planning_repository.get_session(pool, item_id), "Session"
    else:
        item, name = await planning_repository.get_event(pool, item_id), "Event"
    plan = item and await planning_repository.get_plan(pool, item["plan_id"], user_id)
    if not plan:
        raise NotFoundError(f"{name} not found")
    return item, plan


def _is_available(item_type: ItemType, item, plan) -> bool:
    """Можно ли уже отмечать элемент выполненным."""
    if item_type is ItemType.SESSION:
        return item["start_time"] <= datetime.now(timezone.utc)
    if item["event_type"] in DATE_LOCKED_EVENT_TYPES:
        return item["event_date"] <= _today(plan)
    return True


async def get_completion(pool, user_id: int, item_type: ItemType, item_id: int) -> dict:
    """Состояние отметки: нужно экрану занятия или события."""
    item, plan = await _load_item(pool, user_id, item_type, item_id)
    active = await completion_repository.list_active(pool, [item["plan_id"]])
    completion = next(
        (
            row for row in active
            if row["item_type"] == item_type.value and row["item_id"] == item_id
        ),
        None,
    )
    available = _is_available(item_type, item, plan)
    return {
        "completed": completion is not None,
        "completion": serialize(completion) if completion else None,
        "available": available,
        "can_edit": plan["role"] == OWNER_ROLE,
    }


def _completion_minutes(item_type: ItemType, data, partial: bool) -> int | None:
    """actual_minutes из тела запроса. Время есть только у занятий."""
    fields = _parse(data, _COMPLETION_FIELDS, required=(), partial=partial)
    minutes = fields.get("actual_minutes")
    if item_type is ItemType.EVENT and minutes is not None:
        raise ValidationError("actual_minutes is only allowed for sessions")
    return minutes


async def mark_completed(
    pool, user_id: int, item_type: ItemType, item_id: int, data=None
) -> dict:
    item, plan = await _load_item(pool, user_id, item_type, item_id)
    _require_owner(plan)
    if not _is_available(item_type, item, plan):
        if item_type is ItemType.SESSION:
            raise ConflictError("This session has not started yet")
        raise ConflictError("This event has not happened yet")

    minutes = _completion_minutes(item_type, {} if data is None else data, False)

    if item_type is ItemType.SESSION:
        snapshot = {
            "item_kind": item["activity_type"],
            "planned_minutes": item["duration_minutes"],
            # без уточнения фактическое время равно плановому
            "actual_minutes": minutes or item["duration_minutes"],
            "scheduled_at": item["start_time"],
        }
    else:
        snapshot = {
            "item_kind": item["event_type"],
            "scheduled_date": item["event_date"],
        }
    row = await completion_repository.create_completion(
        pool,
        plan_id=item["plan_id"],
        item_type=item_type.value,
        item_id=item_id,
        title=item["title"],
        completed_by=user_id,
        **snapshot,
    )
    if row is None:
        raise ConflictError("Already marked as completed")
    return serialize(row)


async def update_completion(
    pool, user_id: int, item_type: ItemType, item_id: int, data
) -> dict:
    """Исправляет фактическое время уже отмеченного занятия."""
    _, plan = await _load_item(pool, user_id, item_type, item_id)
    _require_owner(plan)
    if item_type is not ItemType.SESSION:
        raise ValidationError("actual_minutes is only allowed for sessions")
    minutes = _completion_minutes(item_type, data, True)
    if minutes is None:
        raise ValidationError("actual_minutes must be an integer")
    row = await completion_repository.set_actual_minutes(
        pool, item_type.value, item_id, minutes
    )
    if row is None:
        raise NotFoundError("Completion not found")
    return serialize(row)


async def unmark_completed(pool, user_id: int, item_type: ItemType, item_id: int) -> None:
    _, plan = await _load_item(pool, user_id, item_type, item_id)
    _require_owner(plan)
    if not await completion_repository.revoke_completion(pool, item_type.value, item_id):
        raise NotFoundError("Completion not found")


async def list_history(pool, user_id: int, plan_id: int, limit=None, offset=None):
    await _get_plan_or_404(pool, plan_id, user_id)
    limit, offset = parse_pagination(limit, offset)
    rows = await completion_repository.list_history(pool, plan_id, limit, offset)
    return [serialize(row) for row in rows]


# ---------- расчёт прогресса ----------

def _counter(done: int, total: int) -> dict:
    percent = round(done * 100 / total, 1) if total else 0
    return {"done": done, "total": total, "percent": percent}


def _session_minutes(completion) -> int:
    """Фактическое время занятия; у старых отметок берётся плановое."""
    return completion["actual_minutes"] or completion["planned_minutes"]


def _task_minutes(tasks) -> int:
    """Время выполненных задач. Связанные с занятием не считаются повторно."""
    return sum(
        row["actual_minutes"] or 0
        for row in tasks
        if row["status"] == TaskStatus.DONE.value and row["study_session_id"] is None
    )


async def _calculate(pool, plan_ids: list[int]) -> dict[int, dict]:
    """Прогресс по нескольким планам за фиксированное число запросов.

    Учитываются только существующие занятия и события; отметки удалённых
    остаются в истории, но на проценты не влияют.
    """
    sessions = await planning_repository.list_sessions(pool, plan_ids)
    events = await planning_repository.list_events(pool, plan_ids)
    completions = await completion_repository.list_active(pool, plan_ids)
    tasks = await task_repository.list_tasks(pool, plan_ids)
    marked = {(row["item_type"], row["item_id"]): row for row in completions}

    result = {}
    for plan_id in plan_ids:
        plan_sessions = [row for row in sessions if row["plan_id"] == plan_id]
        plan_events = [row for row in events if row["plan_id"] == plan_id]
        plan_tasks = [row for row in tasks if row["plan_id"] == plan_id]
        done_sessions = [
            row for row in plan_sessions
            if (ItemType.SESSION.value, row["study_session_id"]) in marked
        ]
        done_events = [
            row for row in plan_events
            if (ItemType.EVENT.value, row["event_id"]) in marked
        ]
        task_counter = _task_counter(plan_tasks)

        result[plan_id] = {
            "sessions": _counter(len(done_sessions), len(plan_sessions)),
            "events": _counter(len(done_events), len(plan_events)),
            "tasks": task_counter,
            "overall": _counter(
                len(done_sessions) + len(done_events) + task_counter["done"],
                len(plan_sessions) + len(plan_events) + len(plan_tasks),
            ),
            "minutes": {
                "planned": sum(r["duration_minutes"] for r in plan_sessions),
                "done": _task_minutes(plan_tasks) + sum(
                    _session_minutes(
                        marked[(ItemType.SESSION.value, r["study_session_id"])]
                    )
                    for r in done_sessions
                ),
            },
            "completed_session_ids": [r["study_session_id"] for r in done_sessions],
            "completed_event_ids": [r["event_id"] for r in done_events],
        }
    return result


def _task_counter(tasks) -> dict:
    by_status = {status.value: 0 for status in TaskStatus}
    for row in tasks:
        by_status[row["status"]] += 1
    return {
        **_counter(by_status[TaskStatus.DONE.value], len(tasks)),
        "by_status": by_status,
    }


def _plan_info(plan) -> dict:
    return {"plan_id": plan["plan_id"], "title": plan["title"], "role": plan["role"]}


async def get_plan_progress(pool, user_id: int, plan_id: int) -> dict:
    plan = await _get_plan_or_404(pool, plan_id, user_id)
    progress = (await _calculate(pool, [plan_id]))[plan_id]
    return {**_plan_info(plan), **progress}


async def get_summary(pool, user_id: int) -> dict:
    """Сводка по всем доступным пользователю планам."""
    plans = await planning_repository.list_plans(pool, user_id)
    progress = await _calculate(pool, [plan["plan_id"] for plan in plans])
    items = [{**_plan_info(p), **progress[p["plan_id"]]} for p in plans]
    done = sum(item["overall"]["done"] for item in items)
    total = sum(item["overall"]["total"] for item in items)
    personal = await task_repository.list_personal_tasks(pool, user_id)
    return {
        # личные задачи считаются отдельно и в проценты планов не входят
        "personal_tasks": {
            **_task_counter(personal),
            "minutes": _task_minutes(personal),
        },
        "overall": _counter(done, total),
        "minutes": {
            "planned": sum(item["minutes"]["planned"] for item in items),
            "done": sum(item["minutes"]["done"] for item in items),
        },
        "plans": items,
    }


# ---------- задачи ----------

async def _load_task(pool, user_id: int, task_id: int):
    task = await task_repository.get_task(pool, task_id)
    if task is None:
        plan = None
    elif task["plan_id"] is None:
        plan = _PERSONAL if task["created_by"] == user_id else None
    else:
        plan = await planning_repository.get_plan(pool, task["plan_id"], user_id)
    if not plan:
        raise NotFoundError("Task not found")
    return task, plan


async def _check_session_link(pool, plan_id: int | None, fields: dict) -> None:
    session_id = fields.get("study_session_id")
    if session_id is None:
        return
    if plan_id is None:
        raise ValidationError("A personal task cannot be linked to a session")
    session = await planning_repository.get_session(pool, session_id)
    if session is None or session["plan_id"] != plan_id:
        raise ValidationError("study_session_id must refer to a session of this plan")


async def create_task(pool: asyncpg.Pool, user_id: int, plan_id: int, data) -> dict:
    plan = await _get_plan_or_404(pool, plan_id, user_id)
    _require_owner(plan)
    fields = _parse(data, _TASK_FIELDS, required=("title",), partial=False)
    await _check_session_link(pool, plan_id, fields)
    return serialize(await task_repository.create_task(pool, plan_id, user_id, fields))


async def create_personal_task(pool: asyncpg.Pool, user_id: int, data) -> dict:
    fields = _parse(data, _TASK_FIELDS, required=("title",), partial=False)
    if data.get("plan_id") is not None:
        raise ValidationError("Use /plans/{plan_id}/tasks to create a plan task")
    await _check_session_link(pool, None, fields)
    return serialize(await task_repository.create_task(pool, None, user_id, fields))


async def list_all_tasks(pool, user_id: int) -> dict:
    """Личные задачи и задачи всех доступных планов (общий список)."""
    plans = await planning_repository.list_plans(pool, user_id)
    rows = await task_repository.list_tasks(pool, [p["plan_id"] for p in plans])
    personal = await task_repository.list_personal_tasks(pool, user_id)
    return {
        "personal": [serialize(r) for r in personal],
        "plans": [
            {
                **_plan_info(p),
                "tasks": [serialize(r) for r in rows if r["plan_id"] == p["plan_id"]],
            }
            for p in plans
        ],
    }


async def list_tasks(pool, user_id: int, plan_id: int) -> list[dict]:
    await _get_plan_or_404(pool, plan_id, user_id)
    return [serialize(r) for r in await task_repository.list_tasks(pool, [plan_id])]


async def get_task(pool, user_id: int, task_id: int) -> dict:
    task, plan = await _load_task(pool, user_id, task_id)
    return {**serialize(task), "role": plan["role"]}


async def update_task(pool, user_id: int, task_id: int, data) -> dict:
    task, plan = await _load_task(pool, user_id, task_id)
    _require_owner(plan)
    fields = _parse(data, _TASK_FIELDS, required=(), partial=True)
    # Прежнюю связь не перепроверяем: занятие могли уже удалить.
    if fields.get("study_session_id") != task["study_session_id"]:
        await _check_session_link(pool, task["plan_id"], fields)
    row = await task_repository.update_task(pool, task_id, user_id, fields)
    if row is None:
        raise NotFoundError("Task not found")
    return serialize(row)


async def delete_task(pool, user_id: int, task_id: int) -> None:
    _, plan = await _load_task(pool, user_id, task_id)
    _require_owner(plan)
    if not await task_repository.delete_task(pool, task_id):
        raise NotFoundError("Task not found")


async def list_task_history(pool, user_id: int, task_id: int, limit=None, offset=None):
    await _load_task(pool, user_id, task_id)
    limit, offset = parse_pagination(limit, offset)
    rows = await task_repository.list_task_status_history(pool, task_id, limit, offset)
    return [serialize(row) for row in rows]


async def list_plan_task_history(
    pool, user_id: int, plan_id: int, limit=None, offset=None
):
    await _get_plan_or_404(pool, plan_id, user_id)
    limit, offset = parse_pagination(limit, offset)
    rows = await task_repository.list_plan_status_history(pool, plan_id, limit, offset)
    return [serialize(row) for row in rows]


# ---------- цели ----------

def _check_goal_limits(metric: str, target_value) -> None:
    if metric == GoalMetric.COMPLETION_PERCENT.value and target_value > 100:
        raise ValidationError("target_value must not exceed 100 for completion_percent")


def _with_result(goal, progress: dict, today: date) -> dict:
    """Добавляет к цели текущее значение и сравнение с плановым."""
    current = {
        GoalMetric.STUDY_HOURS.value: round(progress["minutes"]["done"] / 60, 2),
        GoalMetric.COMPLETED_SESSIONS.value: progress["sessions"]["done"],
        GoalMetric.COMPLETED_TASKS.value: progress["tasks"]["done"],
        GoalMetric.COMPLETION_PERCENT.value: progress["overall"]["percent"],
    }[goal["metric"]]
    result = serialize(goal)
    target = result["target_value"]
    if current >= target:
        state = "achieved"
    elif goal["deadline"] and goal["deadline"] < today:
        state = "overdue"
    else:
        state = "in_progress"
    return {
        **result,
        "current_value": current,
        "percent": min(100, round(current * 100 / target, 1)),
        "state": state,
    }


async def _goal_response(pool, plan, goal) -> dict:
    progress = (await _calculate(pool, [plan["plan_id"]]))[plan["plan_id"]]
    return _with_result(goal, progress, _today(plan))


async def _load_goal(pool, user_id: int, goal_id: int):
    goal = await goal_repository.get_goal(pool, goal_id)
    plan = goal and await planning_repository.get_plan(pool, goal["plan_id"], user_id)
    if not plan:
        raise NotFoundError("Goal not found")
    return goal, plan


async def create_goal(pool, user_id: int, plan_id: int, data) -> dict:
    plan = await _get_plan_or_404(pool, plan_id, user_id)
    _require_owner(plan)
    fields = _parse(
        data,
        _GOAL_FIELDS,
        required=("title", "metric", "target_value"),
        partial=False,
    )
    _check_goal_limits(fields["metric"], fields["target_value"])
    goal = await goal_repository.create_goal(pool, plan_id, fields)
    return await _goal_response(pool, plan, goal)


async def list_goals(pool, user_id: int, plan_id: int) -> list[dict]:
    plan = await _get_plan_or_404(pool, plan_id, user_id)
    goals = await goal_repository.list_goals(pool, plan_id)
    progress = (await _calculate(pool, [plan_id]))[plan_id]
    today = _today(plan)
    return [_with_result(goal, progress, today) for goal in goals]


async def get_goal(pool, user_id: int, goal_id: int) -> dict:
    goal, plan = await _load_goal(pool, user_id, goal_id)
    return {**await _goal_response(pool, plan, goal), "role": plan["role"]}


async def update_goal(pool, user_id: int, goal_id: int, data) -> dict:
    goal, plan = await _load_goal(pool, user_id, goal_id)
    _require_owner(plan)
    fields = _parse(data, _GOAL_FIELDS, required=(), partial=True)
    _check_goal_limits(
        fields.get("metric", goal["metric"]),
        fields.get("target_value", goal["target_value"]),
    )
    row = await goal_repository.update_goal(pool, goal_id, fields)
    if row is None:
        raise NotFoundError("Goal not found")
    return await _goal_response(pool, plan, row)


async def delete_goal(pool, user_id: int, goal_id: int) -> None:
    _, plan = await _load_goal(pool, user_id, goal_id)
    _require_owner(plan)
    if not await goal_repository.delete_goal(pool, goal_id):
        raise NotFoundError("Goal not found")
