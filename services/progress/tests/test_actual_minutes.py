import pytest

from conftest import API, add_event, add_member, add_session


def session_url(session_id: int) -> str:
    return f"{API}/sessions/{session_id}/completion"


async def plan_minutes(client, headers, plan) -> dict:
    url = f"{API}/plans/{plan['plan_id']}/progress"
    return (await (await client.get(url, headers=headers)).json())["minutes"]


async def create_task(client, headers, url, **fields):
    return await client.post(url, json={"title": "t", **fields}, headers=headers)


# ---------- занятия ----------

async def test_mark_without_body_uses_planned(client, db, auth_headers, plan):
    url = session_url(await add_session(db, plan["plan_id"], minutes=60))
    body = await (await client.post(url, headers=auth_headers)).json()
    assert body["actual_minutes"] == 60


async def test_mark_and_change_actual_minutes(client, db, auth_headers, plan):
    url = session_url(await add_session(db, plan["plan_id"], minutes=60))
    response = await client.post(url, json={"actual_minutes": 45}, headers=auth_headers)
    assert (await response.json())["actual_minutes"] == 45
    assert (await plan_minutes(client, auth_headers, plan))["done"] == 45

    response = await client.patch(url, json={"actual_minutes": 90}, headers=auth_headers)
    assert response.status == 200
    assert await plan_minutes(client, auth_headers, plan) == {"planned": 60, "done": 90}


async def test_old_completion_falls_back_to_planned(client, db, auth_headers, plan):
    session_id = await add_session(db, plan["plan_id"], minutes=50)
    await client.post(session_url(session_id), headers=auth_headers)
    await db.execute(
        "UPDATE progress.completions SET actual_minutes = NULL WHERE plan_id = $1",
        plan["plan_id"],
    )
    assert (await plan_minutes(client, auth_headers, plan))["done"] == 50


@pytest.mark.parametrize("value", [0, 1441, 1.5, "30", True])
async def test_invalid_session_minutes(client, db, auth_headers, plan, value):
    url = session_url(await add_session(db, plan["plan_id"]))
    response = await client.post(url, json={"actual_minutes": value}, headers=auth_headers)
    assert response.status == 400


@pytest.mark.parametrize("body", [{}, {"actual_minutes": None}])
async def test_change_requires_value(client, db, auth_headers, plan, body):
    url = session_url(await add_session(db, plan["plan_id"]))
    await client.post(url, headers=auth_headers)
    assert (await client.patch(url, json=body, headers=auth_headers)).status == 400


async def test_change_without_mark(client, db, auth_headers, plan):
    url = session_url(await add_session(db, plan["plan_id"]))
    response = await client.patch(url, json={"actual_minutes": 5}, headers=auth_headers)
    assert response.status == 404


async def test_member_cannot_change(
    client, db, auth_headers, other_headers, plan, other_user
):
    url = session_url(await add_session(db, plan["plan_id"]))
    await client.post(url, headers=auth_headers)
    await add_member(db, plan["plan_id"], other_user)
    response = await client.patch(url, json={"actual_minutes": 5}, headers=other_headers)
    assert response.status == 403


async def test_event_has_no_time(client, db, auth_headers, plan):
    url = f"{API}/events/{await add_event(db, plan['plan_id'])}/completion"
    response = await client.post(url, json={"actual_minutes": 5}, headers=auth_headers)
    assert response.status == 400
    assert (await client.post(url, headers=auth_headers)).status == 201
    response = await client.patch(url, json={"actual_minutes": 5}, headers=auth_headers)
    assert response.status == 400


# ---------- задачи и цели ----------

async def test_only_done_unlinked_tasks_add_time(client, db, auth_headers, plan):
    url = f"{API}/plans/{plan['plan_id']}/tasks"
    session_id = await add_session(db, plan["plan_id"], minutes=60)
    await create_task(client, auth_headers, url, status="done", actual_minutes=30)
    await create_task(client, auth_headers, url, actual_minutes=100)
    await create_task(
        client, auth_headers, url,
        status="done", actual_minutes=200, study_session_id=session_id,
    )
    goal = await client.post(
        f"{API}/plans/{plan['plan_id']}/goals",
        json={"title": "g", "metric": "study_hours", "target_value": 1},
        headers=auth_headers,
    )
    assert (await goal.json())["current_value"] == 0.5
    assert (await plan_minutes(client, auth_headers, plan))["done"] == 30


async def test_task_minutes_can_be_changed_and_cleared(client, auth_headers, plan):
    url = f"{API}/plans/{plan['plan_id']}/tasks"
    task = await (await create_task(client, auth_headers, url)).json()
    assert task["actual_minutes"] is None
    task_url = f"{API}/tasks/{task['task_id']}"
    for value in (25, None):
        response = await client.patch(
            task_url, json={"actual_minutes": value}, headers=auth_headers
        )
        assert (await response.json())["actual_minutes"] == value
    response = await client.patch(
        task_url, json={"actual_minutes": 0}, headers=auth_headers
    )
    assert response.status == 400


async def test_personal_task_minutes_are_separate(client, auth_headers):
    await create_task(
        client, auth_headers, f"{API}/tasks", status="done", actual_minutes=15
    )
    body = await (await client.get(f"{API}/summary", headers=auth_headers)).json()
    assert body["personal_tasks"]["minutes"] == 15
    assert body["minutes"]["done"] == 0
