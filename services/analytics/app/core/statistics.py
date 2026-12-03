"""Расчёт показателей. Без обращений к БД: на вход уже загруженные строки.

Правила отнесения к периоду:
- занятие по дате его начала, событие по своей дате;
- задача по сроку или по дате выполнения;
- время задачи по дате выполнения.
"""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.periods import Period
from app.domain.models import ACTIVITY_TYPES, DEADLINE_EVENT_TYPE


@dataclass(frozen=True)
class Data:
    sessions: list
    events: list
    completions: list
    tasks: list


def _local(moment: datetime | None, zone: ZoneInfo) -> date | None:
    return moment.astimezone(zone).date() if moment else None


def _counter(done: int, total: int) -> dict:
    percent = round(done * 100 / total, 1) if total else 0
    return {"done": done, "total": total, "percent": percent}


def _marks(data: Data) -> dict:
    return {(row["item_type"], row["item_id"]): row for row in data.completions}


def _done_on(task, zone: ZoneInfo) -> date | None:
    """Дата выполнения; None, если задача сейчас не выполнена."""
    return _local(task["done_at"], zone) if task["status"] == "done" else None


def _sessions(data: Data, period: Period, zone: ZoneInfo) -> list[tuple]:
    """Пары (занятие, фактические минуты или None, если не выполнено)."""
    marks = _marks(data)
    result = []
    for row in data.sessions:
        if not period.contains(_local(row["start_time"], zone)):
            continue
        mark = marks.get(("session", row["study_session_id"]))
        minutes = (mark["actual_minutes"] or mark["planned_minutes"]) if mark else None
        result.append((row, minutes))
    return result


def _timed_tasks(data: Data, period: Period, zone: ZoneInfo) -> list:
    """Выполненные в периоде задачи, чьё время идёт в сумму.

    Задачи, связанные с занятием, не считаются, чтобы не удвоить часы.
    """
    return [
        row for row in data.tasks
        if row["study_session_id"] is None and period.contains(_done_on(row, zone))
    ]


def _task_minutes(tasks) -> int:
    return sum(row["actual_minutes"] or 0 for row in tasks)


def _time_block(sessions: list[tuple], tasks: list) -> dict:
    session_minutes = sum(minutes or 0 for _, minutes in sessions)
    task_minutes = _task_minutes(tasks)
    return {
        "planned_minutes": sum(row["duration_minutes"] for row, _ in sessions),
        "actual_minutes": session_minutes + task_minutes,
        "session_minutes": session_minutes,
        "task_minutes": task_minutes,
    }


def time_statistics(data: Data, plans: list, period: Period, zone: ZoneInfo) -> dict:
    sessions = _sessions(data, period, zone)
    tasks = _timed_tasks(data, period, zone)
    by_plan = [
        {
            "plan_id": plan["plan_id"],
            "title": plan["title"],
            **_time_block(
                [pair for pair in sessions if pair[0]["plan_id"] == plan["plan_id"]],
                [row for row in tasks if row["plan_id"] == plan["plan_id"]],
            ),
        }
        for plan in plans
    ]
    by_type = []
    for kind in ACTIVITY_TYPES:
        pairs = [pair for pair in sessions if pair[0]["activity_type"] == kind]
        by_type.append({
            "activity_type": kind,
            "planned_minutes": sum(row["duration_minutes"] for row, _ in pairs),
            "actual_minutes": sum(minutes or 0 for _, minutes in pairs),
        })
    return {
        **_time_block(sessions, tasks),
        "personal_task_minutes": _task_minutes(
            [row for row in tasks if row["plan_id"] is None]
        ),
        "by_plan": by_plan,
        "by_activity_type": by_type,
    }


def execution_statistics(data: Data, period: Period, zone: ZoneInfo) -> dict:
    """Сколько из запланированного на период выполнено."""
    marks = _marks(data)
    sessions = _sessions(data, period, zone)
    events = [row for row in data.events if period.contains(row["event_date"])]
    tasks = [
        row for row in data.tasks
        if period.start is None
        or period.contains(row["due_date"])
        or period.contains(_done_on(row, zone))
    ]
    return {
        "sessions": _counter(
            sum(1 for _, minutes in sessions if minutes is not None), len(sessions)
        ),
        "events": _counter(
            sum(1 for row in events if ("event", row["event_id"]) in marks), len(events)
        ),
        "tasks": _counter(sum(1 for row in tasks if row["status"] == "done"), len(tasks)),
    }


def deadline_statistics(
    data: Data, period: Period, zone: ZoneInfo, today: date
) -> dict:
    """Задачи со сроком и события типа deadline, чей срок попадает в период."""
    marks = _marks(data)
    items = [
        (row["due_date"], _done_on(row, zone), row["status"] == "done")
        for row in data.tasks
        if period.contains(row["due_date"])
    ]
    for row in data.events:
        if row["event_type"] != DEADLINE_EVENT_TYPE:
            continue
        if period.contains(row["event_date"]):
            mark = marks.get(("event", row["event_id"]))
            done_on = _local(mark["completed_at"], zone) if mark else None
            items.append((row["event_date"], done_on, mark is not None))

    result = {"on_time": 0, "late": 0, "overdue": 0, "pending": 0}
    for due, done_on, done in items:
        if done:
            # без даты в истории считаем, что срок соблюдён
            state = "late" if done_on and done_on > due else "on_time"
        else:
            state = "overdue" if due < today else "pending"
        result[state] += 1
    judged = len(items) - result["pending"]
    percent = round(result["on_time"] * 100 / judged, 1) if judged else None
    return {"total": len(items), **result, "on_time_percent": percent}
