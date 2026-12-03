import pytest

from conftest import API, add_member, add_session


def tasks_url(plan: dict) -> str:
    return f"{API}/plans/{plan['plan_id']}/tasks"


@pytest.fixture
async def task(client, auth_headers, plan):
    response = await client.post(
        tasks_url(plan), json={"title": "Read chapter"}, headers=auth_headers
    )
    assert response.status == 201
    return await response.json()


def task_url(task: dict) -> str:
    return f"{API}/tasks/{task['task_id']}"


async def history(client, headers, task) -> list[tuple]:
    response = await client.get(f"{task_url(task)}/history", headers=headers)
    assert response.status == 200
    return [(h["old_status"], h["new_status"]) for h in await response.json()]


async def test_new_task_is_not_started(client, auth_headers, task):
    assert task["status"] == "not_started"
    assert await history(client, auth_headers, task) == [(None, "not_started")]


async def test_status_changes_are_recorded(client, auth_headers, task):
    for status in ("in_progress", "postponed", "done"):
        response = await client.patch(
            task_url(task), json={"status": status}, headers=auth_headers
        )
        assert response.status == 200
    # изменение названия или тот же статус записи не добавляют
    await client.patch(task_url(task), json={"title": "New"}, headers=auth_headers)
    await client.patch(task_url(task), json={"status": "done"}, headers=auth_headers)
    assert await history(client, auth_headers, task) == [
        ("postponed", "done"),
        ("in_progress", "postponed"),
        ("not_started", "in_progress"),
        (None, "not_started"),
    ]


async def test_delete_hides_task_but_keeps_history(client, auth_headers, plan, task):
    assert (await client.delete(task_url(task), headers=auth_headers)).status == 204
    assert (await client.get(task_url(task), headers=auth_headers)).status == 404
    response = await client.get(tasks_url(plan), headers=auth_headers)
    assert await response.json() == []
    response = await client.get(
        f"{API}/plans/{plan['plan_id']}/task-history", headers=auth_headers
    )
    entries = await response.json()
    assert len(entries) == 1 and entries[0]["deleted_at"] is not None


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"title": "  "},
        {"title": "x" * 201},
        {"title": "t", "status": "unknown"},
        {"title": "t", "due_date": "tomorrow"},
        {"title": "t", "study_session_id": "1"},
        {"title": "t", "study_session_id": 99999999999},
    ],
)
async def test_invalid_task(client, auth_headers, plan, body):
    response = await client.post(tasks_url(plan), json=body, headers=auth_headers)
    assert response.status == 400


async def test_invalid_json(client, auth_headers, plan):
    response = await client.post(tasks_url(plan), data="{", headers=auth_headers)
    assert response.status == 400


async def test_link_to_session(client, db, auth_headers, plan, task):
    session_id = await add_session(db, plan["plan_id"])
    response = await client.patch(
        task_url(task), json={"study_session_id": session_id}, headers=auth_headers
    )
    assert (await response.json())["study_session_id"] == session_id

    # после удаления занятия задачу по-прежнему можно редактировать
    await db.execute(
        "DELETE FROM planning.study_sessions WHERE study_session_id = $1", session_id
    )
    response = await client.patch(
        task_url(task),
        json={"title": "Still editable", "study_session_id": session_id},
        headers=auth_headers,
    )
    assert response.status == 200


async def test_link_to_missing_session(client, auth_headers, task):
    response = await client.patch(
        task_url(task), json={"study_session_id": 2147483647}, headers=auth_headers
    )
    assert response.status == 400


async def test_member_reads_only(client, db, other_headers, plan, task, other_user):
    await add_member(db, plan["plan_id"], other_user)
    assert (await client.get(task_url(task), headers=other_headers)).status == 200
    for method, url, body in (
        ("POST", tasks_url(plan), {"title": "t"}),
        ("PATCH", task_url(task), {"status": "done"}),
        ("DELETE", task_url(task), None),
    ):
        response = await client.request(method, url, json=body, headers=other_headers)
        assert response.status == 403


async def test_outsider_sees_nothing(client, other_headers, plan, task):
    assert (await client.get(tasks_url(plan), headers=other_headers)).status == 404
    assert (await client.get(task_url(task), headers=other_headers)).status == 404
