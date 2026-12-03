"""Динамика, серии, темп к целям, проблемные направления и рекомендации.

Рекомендации возвращаются как код и числа: украинский текст составляет интерфейс.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core import statistics
from app.core.periods import Period
from app.domain.models import (
    ACTIVITY_TYPES,
    DEADLINE_EVENT_TYPE,
    INACTIVE_DAYS,
    LOW_PERCENT,
    MAX_OVERDUE_LISTED,
    MIN_ITEMS,
    MIN_PLANNED_MINUTES,
    PACE_WINDOW_DAYS,
    POSTPONED_LIMIT,
    TIME_RATIO,
    PeriodType,
)

ALL_TIME = Period(PeriodType.ALL, None, None)


def _range(start: date, end: date) -> Period:
    return Period(PeriodType.CUSTOM, start, end)


def _percent(done: int, total: int) -> float:
    return round(done * 100 / total, 1) if total else 0


# ---------- динамика ----------

def _week(data, zone: ZoneInfo, start: date) -> dict:
    period = _range(start, start + timedelta(days=6))
    sessions = statistics._sessions(data, period, zone)
    tasks = statistics._timed_tasks(data, period, zone)
    block = statistics._time_block(sessions, tasks)
    return {
        "from": period.start.isoformat(),
        "to": period.end.isoformat(),
        "planned_minutes": block["planned_minutes"],
        "actual_minutes": block["actual_minutes"],
        "sessions_done": sum(1 for _, minutes in sessions if minutes is not None),
        "sessions_total": len(sessions),
        "tasks_done": sum(
            1 for row in data.tasks if period.contains(statistics._done_on(row, zone))
        ),
    }


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def weekly_series(data, zone: ZoneInfo, today: date, weeks: int) -> list[dict]:
    """Последние недели по порядку; последняя - текущая, ещё не закончена."""
    first = _monday(today) - timedelta(weeks=weeks - 1)
    return [_week(data, zone, first + timedelta(weeks=i)) for i in range(weeks)]


def last_change(data, zone: ZoneInfo, today: date) -> dict:
    """Изменение между двумя последними полными неделями."""
    current = _monday(today)
    last = _week(data, zone, current - timedelta(weeks=1))
    previous = _week(data, zone, current - timedelta(weeks=2))
    return {
        key: last[key] - previous[key]
        for key in ("actual_minutes", "sessions_done", "tasks_done")
    }


def _active_days(data, zone: ZoneInfo, today: date) -> set[date]:
    """Дни с выполненным занятием (по дате занятия) или задачей."""
    days = {
        statistics._local(row["start_time"], zone)
        for row, minutes in statistics._sessions(data, ALL_TIME, zone)
        if minutes is not None
    }
    days |= {statistics._done_on(row, zone) for row in data.tasks}
    return {day for day in days if day and day <= today}


def streaks(data, zone: ZoneInfo, today: date) -> dict:
    days = _active_days(data, zone, today)
    longest = run = 0
    previous = None
    for day in sorted(days):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    # сегодняшний день ещё не закончен, поэтому серия может тянуться со вчера
    day = today if today in days else today - timedelta(days=1)
    current = 0
    while day in days:
        current += 1
        day -= timedelta(days=1)
    return {"current": current, "longest": longest, "active_today": today in days}


# ---------- цели ----------

def _goal_value(data, plan_id: int, metric: str, zone: ZoneInfo, period: Period):
    """Значение метрики плана. Те же правила, что у целей в progress.

    С ограниченным периодом - сколько достигнуто за него.
    """
    sessions = [
        pair for pair in statistics._sessions(data, period, zone)
        if pair[0]["plan_id"] == plan_id
    ]
    tasks = [row for row in data.tasks if row["plan_id"] == plan_id]
    done_tasks = [
        row for row in tasks
        if row["status"] == "done"
        and (period.start is None or period.contains(statistics._done_on(row, zone)))
    ]
    done_sessions = sum(1 for _, minutes in sessions if minutes is not None)
    if metric == "study_hours":
        timed = [row for row in done_tasks if row["study_session_id"] is None]
        minutes = sum(m or 0 for _, m in sessions) + statistics._task_minutes(timed)
        return round(minutes / 60, 2)
    if metric == "completed_sessions":
        return done_sessions
    if metric == "completed_tasks":
        return len(done_tasks)
    marks = statistics._marks(data)
    events = [row for row in data.events if row["plan_id"] == plan_id]
    done_events = sum(1 for row in events if ("event", row["event_id"]) in marks)
    return _percent(
        done_sessions + done_events + len(done_tasks),
        len(sessions) + len(events) + len(tasks),
    )


def goal_pace(data, goals, plans, zone: ZoneInfo, today: date) -> list[dict]:
    """Состояние: achieved, overdue, no_deadline, on_track или at_risk."""
    titles = {plan["plan_id"]: plan["title"] for plan in plans}
    window = _range(today - timedelta(days=PACE_WINDOW_DAYS - 1), today)
    result = []
    for goal in goals:
        metric, deadline = goal["metric"], goal["deadline"]
        target = float(goal["target_value"])
        current = _goal_value(data, goal["plan_id"], metric, zone, ALL_TIME)
        percentage = metric == "completion_percent"
        recent = required = None
        if not percentage:
            amount = _goal_value(data, goal["plan_id"], metric, zone, window)
            recent = round(amount * 7 / PACE_WINDOW_DAYS, 2)
        if current >= target:
            state = "achieved"
        elif deadline is None:
            state = "no_deadline"
        elif deadline < today:
            state = "overdue"
        else:
            weeks_left = ((deadline - today).days + 1) / 7
            required = round((target - current) / max(weeks_left, 1), 2)
            if percentage:
                # ожидаем равномерное движение от создания цели до срока
                created = statistics._local(goal["created_at"], zone)
                elapsed = (today - created).days / max((deadline - created).days, 1)
                on_track = current >= target * min(max(elapsed, 0), 1)
            else:
                on_track = current + recent * weeks_left >= target
            state = "on_track" if on_track else "at_risk"
        result.append({
            "goal_id": goal["goal_id"],
            "plan_id": goal["plan_id"],
            "plan_title": titles[goal["plan_id"]],
            "title": goal["title"],
            "metric": metric,
            "target_value": target,
            "current_value": current,
            "percent": min(100, _percent(current, target)),
            "deadline": deadline and deadline.isoformat(),
            "required_per_week": required,
            "recent_per_week": recent,
            "state": state,
        })
    return result


# ---------- проблемные направления ----------

def _due_items(data, period: Period, zone: ZoneInfo, now: datetime) -> list[tuple]:
    """(plan_id, выполнено) для всего, что уже должно было произойти в периоде."""
    today = now.date()
    marks = statistics._marks(data)
    items = [
        (row["plan_id"], minutes is not None)
        for row, minutes in statistics._sessions(data, period, zone)
        if row["start_time"] <= now
    ]
    items += [
        (row["plan_id"], ("event", row["event_id"]) in marks)
        for row in data.events
        if period.contains(row["event_date"]) and row["event_date"] < today
    ]
    items += [
        (row["plan_id"], row["status"] == "done")
        for row in data.tasks
        if period.contains(row["due_date"]) and row["due_date"] < today
    ]
    return items


def _lagging(done_flags: list[bool]) -> dict | None:
    total, done = len(done_flags), sum(done_flags)
    if total < MIN_ITEMS or _percent(done, total) >= LOW_PERCENT:
        return None
    return {"done": done, "total": total, "percent": _percent(done, total)}


def problem_areas(data, plans, period: Period, zone: ZoneInfo, now: datetime) -> dict:
    """Отставания за период; просроченное - всё, что просрочено на сейчас."""
    today = now.date()
    items = _due_items(data, period, zone, now)
    past = [
        pair for pair in statistics._sessions(data, period, zone)
        if pair[0]["start_time"] <= now
    ]
    lagging_plans = []
    for plan in plans:
        found = _lagging([done for pid, done in items if pid == plan["plan_id"]])
        if found:
            lagging_plans.append(
                {"plan_id": plan["plan_id"], "title": plan["title"], **found}
            )
    lagging_types = []
    for kind in ACTIVITY_TYPES:
        found = _lagging(
            [m is not None for row, m in past if row["activity_type"] == kind]
        )
        if found:
            lagging_types.append({"activity_type": kind, **found})

    overdue = sorted(
        (
            row for row in data.tasks
            if row["status"] != "done" and row["due_date"] and row["due_date"] < today
        ),
        key=lambda row: (row["due_date"], row["task_id"]),
    )
    marks = statistics._marks(data)
    overdue_events = sum(
        1 for row in data.events
        if row["event_type"] == DEADLINE_EVENT_TYPE
        and row["event_date"] < today
        and ("event", row["event_id"]) not in marks
    )
    return {
        "plans": lagging_plans,
        "activity_types": lagging_types,
        "planned_minutes": sum(row["duration_minutes"] for row, _ in past),
        "actual_minutes": sum(minutes or 0 for _, minutes in past),
        "overdue_tasks_total": len(overdue),
        "overdue_tasks": [
            {
                "task_id": row["task_id"],
                "plan_id": row["plan_id"],
                "title": row["title"],
                "due_date": row["due_date"].isoformat(),
            }
            for row in overdue[:MAX_OVERDUE_LISTED]
        ],
        "overdue_deadline_events": overdue_events,
    }


# ---------- рекомендации ----------

def recommendations(
    data, plans, goals: list, problems: dict, zone: ZoneInfo, today: date
) -> list[dict]:
    """Простые правила без ИИ, самые срочные сначала."""
    result = []
    if problems["overdue_tasks_total"]:
        result.append({"code": "overdue_tasks", "count": problems["overdue_tasks_total"]})
    if problems["overdue_deadline_events"]:
        result.append(
            {"code": "overdue_deadlines", "count": problems["overdue_deadline_events"]}
        )
    for goal in goals:
        if goal["state"] in ("at_risk", "overdue"):
            result.append({
                "code": "goal_" + goal["state"],
                **{
                    key: goal[key]
                    for key in (
                        "goal_id", "plan_id", "title", "metric",
                        "required_per_week", "recent_per_week",
                    )
                },
            })
    result += [{"code": "lagging_plan", **row} for row in problems["plans"]]
    result += [{"code": "lagging_activity", **row} for row in problems["activity_types"]]
    planned, actual = problems["planned_minutes"], problems["actual_minutes"]
    if planned >= MIN_PLANNED_MINUTES and actual < planned * TIME_RATIO:
        result.append({
            "code": "time_shortfall",
            "planned_minutes": planned,
            "actual_minutes": actual,
        })
    postponed = sum(1 for row in data.tasks if row["status"] == "postponed")
    if postponed >= POSTPONED_LIMIT:
        result.append({"code": "many_postponed", "count": postponed})
    recent = today - timedelta(days=INACTIVE_DAYS - 1)
    if (plans or data.tasks) and not any(
        day >= recent for day in _active_days(data, zone, today)
    ):
        result.append({"code": "no_activity", "days": INACTIVE_DAYS})
    return result
