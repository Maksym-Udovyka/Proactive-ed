from conftest import API, add_session

ALL_TASKS = f"{API}/tasks"


async def create_personal(client, headers, **body):
    response = await client.post(
        ALL_TASKS, json={"title": "Clean the flat", **body}, headers=headers
    )
    assert response.status == 201
    return await response.json()


async def test_personal_task_lifecycle(client, auth_headers):
    task = await create_personal(client, auth_headers)
    assert task["plan_id"] is None
    url = f"{API}/tasks/{task['task_id']}"

    response = await client.patch(url, json={"status": "done"}, headers=auth_headers)
    assert response.status == 200
    assert (await (await client.get(url, headers=auth_headers)).json())["role"] == "owner"
    history = await (await client.get(f"{url}/history", headers=auth_headers)).json()
    assert [(h["old_status"], h["new_status"]) for h in history] == [
        ("not_started", "done"),
        (None, "not_started"),
    ]

    assert (await client.delete(url, headers=auth_headers)).status == 204
    assert (await client.get(url, headers=auth_headers)).status == 404


async def test_personal_task_is_private(client, auth_headers, other_headers):
    task = await create_personal(client, auth_headers)
    url = f"{API}/tasks/{task['task_id']}"
    for method, target, body in (
        ("GET", url, None),
        ("GET", f"{url}/history", None),
        ("PATCH", url, {"status": "done"}),
        ("DELETE", url, None),
    ):
        response = await client.request(method, target, json=body, headers=other_headers)
        assert response.status == 404
    body = await (await client.get(ALL_TASKS, headers=other_headers)).json()
    assert body["personal"] == []


async def test_personal_task_cannot_use_plan_or_session(client, db, auth_headers, plan):
    session_id = await add_session(db, plan["plan_id"])
    for extra in ({"study_session_id": session_id}, {"plan_id": plan["plan_id"]}):
        response = await client.post(
            ALL_TASKS, json={"title": "t", **extra}, headers=auth_headers
        )
        assert response.status == 400
    task = await create_personal(client, auth_headers)
    response = await client.patch(
        f"{API}/tasks/{task['task_id']}",
        json={"study_session_id": session_id},
        headers=auth_headers,
    )
    assert response.status == 400


async def test_all_tasks_and_summary(client, auth_headers, plan):
    await create_personal(client, auth_headers, status="done")
    await client.post(
        f"{API}/plans/{plan['plan_id']}/tasks",
        json={"title": "Lab 1"},
        headers=auth_headers,
    )
    body = await (await client.get(ALL_TASKS, headers=auth_headers)).json()
    assert [t["title"] for t in body["personal"]] == ["Clean the flat"]
    assert [t["title"] for t in body["plans"][0]["tasks"]] == ["Lab 1"]

    summary = await (await client.get(f"{API}/summary", headers=auth_headers)).json()
    assert summary["personal_tasks"]["done"] == 1
    assert summary["personal_tasks"]["total"] == 1
    assert summary["overall"] == {"done": 0, "total": 1, "percent": 0.0}


async def test_all_tasks_require_token(client):
    assert (await client.get(ALL_TASKS)).status == 401
