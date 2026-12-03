from datetime import datetime, timedelta

import pytest

from conftest import (
    API, ZONE, add_goal, add_plan, add_session, add_task, at, complete_session,
    report,
)


def day(offset: int = 0) -> str:
    return (datetime.now(ZONE).date() + timedelta(days=offset)).isoformat()


def monday(weeks_ago: int) -> str:
    today = datetime.now(ZONE).date()
    return (today - timedelta(days=today.weekday(), weeks=weeks_ago)).isoformat()


def codes(body: dict) -> list[str]:
    return [item["code"] for item in body["recommendations"]]


# ---------- динамика и серии ----------

async def test_weekly_series_and_change(client, db, auth_headers, user, plan):
    for weeks_ago, minutes in ((2, 30), (1, 50)):
        session_id = await add_session(db, plan, at(monday(weeks_ago)))
        await complete_session(db, plan, session_id, minutes)
    await add_task(db, user, plan, done_at=at(monday(1)), minutes=15)

    body = await report(client, auth_headers, "dynamics", weeks="3")
    assert [week["actual_minutes"] for week in body["weeks"]] == [30, 65, 0]
    assert body["weeks"][-1]["from"] == monday(0)
    assert body["change"] == {"actual_minutes": 35, "sessions_done": 0, "tasks_done": 1}


async def test_streaks(client, db, auth_headers, user):
    for offset in (-1, -2, -10, -11, -12):
        await add_task(db, user, done_at=at(day(offset)))
    streaks = (await report(client, auth_headers, "dynamics"))["streaks"]
    assert streaks == {"current": 2, "longest": 3, "active_today": False}


@pytest.mark.parametrize("value", ["0", "53", "x", "-1"])
async def test_invalid_weeks(client, auth_headers, value):
    response = await client.get(
        f"{API}/dynamics", params={"weeks": value}, headers=auth_headers
    )
    assert response.status == 400


# ---------- цели ----------

async def test_goal_states(client, db, auth_headers, user, plan):
    for offset in (-3, -2):
        await add_task(db, user, plan, done_at=at(day(offset)), minutes=60)
    today = datetime.now(ZONE).date()
    achieved = await add_goal(db, plan, "completed_tasks", 2)
    fast = await add_goal(db, plan, "study_hours", 2.5, today + timedelta(days=60))
    slow = await add_goal(db, plan, "study_hours", 100, today + timedelta(days=7))
    late = await add_goal(db, plan, "study_hours", 100, today - timedelta(days=1))
    free = await add_goal(db, plan, "completed_sessions", 5)

    goals = (await report(client, auth_headers, "insights"))["goals"]
    by_id = {goal["goal_id"]: goal for goal in goals}
    assert by_id[achieved]["state"] == "achieved"
    assert by_id[fast]["state"] == "on_track"
    assert by_id[fast]["current_value"] == 2
    assert by_id[fast]["recent_per_week"] == 0.5
    assert by_id[slow]["state"] == "at_risk"
    assert by_id[slow]["required_per_week"] == pytest.approx(85.75)
    assert by_id[late]["state"] == "overdue"
    assert by_id[free]["state"] == "no_deadline"


@pytest.mark.parametrize("done, state", [(True, "on_track"), (False, "at_risk")])
async def test_percent_goal(client, db, auth_headers, user, plan, done, state):
    await add_task(db, user, plan, done_at=at(day(-1)) if done else None)
    await add_task(db, user, plan)
    today = datetime.now(ZONE).date()
    await add_goal(
        db, plan, "completion_percent", 80, today + timedelta(days=10),
        datetime.now(ZONE) - timedelta(days=10),
    )
    goal = (await report(client, auth_headers, "insights"))["goals"][0]
    assert goal["state"] == state


# ---------- проблемы и рекомендации ----------

async def test_problems_and_recommendations(client, db, auth_headers, user, plan):
    for offset in (-3, -2, -1):
        await add_session(db, plan, at(day(offset)), 60, "practice")
    await add_session(db, plan, at(day(3)), 600)  # будущее не считается отставанием
    await add_task(db, user, plan, due=day(-1))

    body = await report(client, auth_headers, "insights", period="all")
    problems = body["problems"]
    assert problems["plans"][0]["total"] == 4
    assert problems["activity_types"][0]["activity_type"] == "practice"
    assert problems["overdue_tasks_total"] == 1
    assert problems["overdue_tasks"][0]["title"] == "T"
    assert (problems["planned_minutes"], problems["actual_minutes"]) == (180, 0)
    assert codes(body) == [
        "overdue_tasks", "lagging_plan", "lagging_activity",
        "time_shortfall", "no_activity",
    ]


async def test_nothing_to_recommend_for_new_user(client, auth_headers):
    body = await report(client, auth_headers, "insights")
    assert (body["goals"], body["recommendations"]) == ([], [])


async def test_foreign_goals_are_hidden(client, db, auth_headers, user, other_user):
    foreign = await add_plan(db, other_user)
    await add_goal(db, foreign, "study_hours", 5)
    await db.execute(
        "INSERT INTO planning.plan_members (plan_id, user_id, role) "
        "VALUES ($1, $2, 'viewer')",
        foreign, user,
    )
    assert (await report(client, auth_headers, "insights"))["goals"] == []


@pytest.mark.parametrize("name", ["dynamics", "insights"])
async def test_requires_token(client, name):
    assert (await client.get(f"{API}/{name}")).status == 401
