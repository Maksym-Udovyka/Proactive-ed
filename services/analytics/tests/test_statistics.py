import pytest

from conftest import (
    API, add_event, add_plan, add_session, add_task, at, complete_event,
    complete_session, statistics,
)

# Прошедшая неделя: понедельник 2 марта - воскресенье 8 марта 2026
WEEK = {"period": "week", "date": "2026-03-04"}


async def test_health_is_public(client):
    assert (await client.get(f"{API}/health")).status == 200


async def test_requires_token(client):
    assert (await client.get(f"{API}/statistics")).status == 401


async def test_empty(client, auth_headers):
    body = await statistics(client, auth_headers)
    assert body["time"]["actual_minutes"] == 0
    assert body["execution"]["tasks"] == {"done": 0, "total": 0, "percent": 0}
    assert body["deadlines"]["on_time_percent"] is None


async def test_time_by_plan_and_type(client, db, auth_headers, user, plan):
    first = await add_session(db, plan, at("2026-03-02"), 60, "lecture")
    second = await add_session(db, plan, at("2026-03-03"), 90, "practice")
    await add_session(db, plan, at("2026-03-04"), 30, "practice")
    await add_session(db, plan, at("2026-03-09"), 500)  # следующая неделя
    await complete_session(db, plan, first, 45)
    await complete_session(db, plan, second, None)  # старая отметка: плановые 60
    await add_task(db, user, plan, done_at=at("2026-03-05"), minutes=20)
    await add_task(db, user, plan, done_at=at("2026-03-05"), minutes=99, session_id=first)
    await add_task(db, user, done_at=at("2026-03-06"), minutes=10)
    await add_task(db, user, done_at=at("2026-02-20"), minutes=77)

    time = (await statistics(client, auth_headers, **WEEK))["time"]
    assert (time["planned_minutes"], time["session_minutes"]) == (180, 105)
    assert (time["task_minutes"], time["actual_minutes"]) == (30, 135)
    assert time["personal_task_minutes"] == 10
    assert time["by_plan"][0]["actual_minutes"] == 125
    by_type = {row["activity_type"]: row for row in time["by_activity_type"]}
    assert by_type["practice"] == {
        "activity_type": "practice", "planned_minutes": 120, "actual_minutes": 60,
    }


async def test_period_uses_user_timezone(client, db, auth_headers, plan):
    # 00:30 понедельника в Киеве - это ещё воскресенье по UTC
    await add_session(db, plan, at("2026-03-02", 0).replace(minute=30), 15)
    time = (await statistics(client, auth_headers, **WEEK))["time"]
    assert time["planned_minutes"] == 15


async def test_execution(client, db, auth_headers, user, plan):
    session_id = await add_session(db, plan, at("2026-03-02"))
    await add_session(db, plan, at("2026-03-03"))
    await complete_session(db, plan, session_id, 60)
    await add_event(db, plan, "2026-03-04", "exam")
    await add_task(db, user, plan, due="2026-03-05")
    await add_task(db, user, plan, due="2026-04-01", done_at=at("2026-03-05"))
    await add_task(db, user, plan, due="2026-04-01")  # не относится к неделе

    execution = (await statistics(client, auth_headers, **WEEK))["execution"]
    assert execution["sessions"] == {"done": 1, "total": 2, "percent": 50.0}
    assert execution["events"] == {"done": 0, "total": 1, "percent": 0.0}
    assert execution["tasks"] == {"done": 1, "total": 2, "percent": 50.0}
    everything = await statistics(client, auth_headers, period="all")
    assert everything["execution"]["tasks"]["total"] == 3


async def test_deadlines(client, db, auth_headers, user, plan):
    await add_task(db, user, plan, due="2026-03-03", done_at=at("2026-03-03", 23))
    await add_task(db, user, plan, due="2026-03-03", done_at=at("2026-03-04", 1))
    await add_task(db, user, due="2026-03-05")
    event_id = await add_event(db, plan, "2026-03-06")
    await complete_event(db, plan, event_id, at("2026-03-05"))
    await add_event(db, plan, "2026-03-06", "exam")  # не дедлайн

    deadlines = (await statistics(client, auth_headers, **WEEK))["deadlines"]
    assert deadlines == {
        "total": 4, "on_time": 2, "late": 1, "overdue": 1, "pending": 0,
        "on_time_percent": 50.0,
    }


async def test_future_deadline_is_pending(client, db, auth_headers, user):
    await add_task(db, user, due="2099-01-01")
    deadlines = (await statistics(client, auth_headers, period="all"))["deadlines"]
    assert (deadlines["pending"], deadlines["on_time_percent"]) == (1, None)


async def test_deleted_task_is_ignored(client, db, auth_headers, user):
    task_id = await add_task(db, user, done_at=at("2026-03-05"), minutes=10)
    await db.execute("UPDATE progress.tasks SET deleted_at = now() WHERE task_id = $1", task_id)
    body = await statistics(client, auth_headers, **WEEK)
    assert body["time"]["actual_minutes"] == 0


@pytest.mark.parametrize("role", ["viewer", "commenter"])
async def test_foreign_plans_are_excluded(
    client, db, auth_headers, user, other_user, role
):
    foreign = await add_plan(db, other_user)
    await db.execute(
        "INSERT INTO planning.plan_members (plan_id, user_id, role) "
        "VALUES ($1, $2, $3::planning.plan_role)",
        foreign, user, role,
    )
    await add_session(db, foreign, at("2026-03-02"))
    await add_task(db, other_user, foreign, due="2026-03-03")
    await add_task(db, other_user, due="2026-03-03")

    body = await statistics(client, auth_headers, **WEEK)
    assert body["time"]["by_plan"] == []
    assert body["execution"]["tasks"]["total"] == 0
    response = await client.get(
        f"{API}/statistics", params={"plan_id": str(foreign)}, headers=auth_headers
    )
    assert response.status == 404


async def test_plan_filter_excludes_personal(client, db, auth_headers, user, plan):
    second = await add_plan(db, user, "Second")
    await add_task(db, user, plan, done_at=at("2026-03-05"), minutes=5)
    await add_task(db, user, second, done_at=at("2026-03-05"), minutes=7)
    await add_task(db, user, done_at=at("2026-03-05"), minutes=11)
    body = await statistics(client, auth_headers, plan_id=str(plan), **WEEK)
    assert body["time"]["actual_minutes"] == 5
    assert [row["plan_id"] for row in body["time"]["by_plan"]] == [plan]


@pytest.mark.parametrize("value", ["abc", "0", "-1", "99999999999", "²"])
async def test_bad_plan_id(client, auth_headers, value):
    response = await client.get(
        f"{API}/statistics", params={"plan_id": value}, headers=auth_headers
    )
    assert response.status == 400
