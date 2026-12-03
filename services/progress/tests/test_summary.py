from conftest import API, add_event, add_member, add_session


def progress_url(plan: dict) -> str:
    return f"{API}/plans/{plan['plan_id']}/progress"


async def test_empty_plan(client, auth_headers, plan):
    body = await (await client.get(progress_url(plan), headers=auth_headers)).json()
    assert body["overall"] == {"done": 0, "total": 0, "percent": 0}
    assert body["minutes"] == {"planned": 0, "done": 0}
    assert body["role"] == "owner"


async def test_counts_and_hours(client, db, auth_headers, plan):
    plan_id = plan["plan_id"]
    done = await add_session(db, plan_id, minutes=60)
    await add_session(db, plan_id, starts_in_hours=24, minutes=30)
    event_id = await add_event(db, plan_id, "deadline")
    await client.post(f"{API}/sessions/{done}/completion", headers=auth_headers)
    await client.post(f"{API}/events/{event_id}/completion", headers=auth_headers)
    for status in ("done", "postponed"):
        await client.post(
            f"{API}/plans/{plan_id}/tasks",
            json={"title": "t", "status": status},
            headers=auth_headers,
        )

    body = await (await client.get(progress_url(plan), headers=auth_headers)).json()
    assert body["sessions"] == {"done": 1, "total": 2, "percent": 50.0}
    assert body["events"] == {"done": 1, "total": 1, "percent": 100.0}
    assert body["tasks"]["done"] == 1
    assert body["tasks"]["by_status"]["postponed"] == 1
    assert body["overall"] == {"done": 3, "total": 5, "percent": 60.0}
    assert body["minutes"] == {"planned": 90, "done": 60}
    assert body["completed_session_ids"] == [done]
    assert body["completed_event_ids"] == [event_id]


async def test_deleted_session_is_not_counted(client, db, auth_headers, plan):
    session_id = await add_session(db, plan["plan_id"])
    await client.post(f"{API}/sessions/{session_id}/completion", headers=auth_headers)
    await db.execute(
        "DELETE FROM planning.study_sessions WHERE study_session_id = $1", session_id
    )
    body = await (await client.get(progress_url(plan), headers=auth_headers)).json()
    assert body["sessions"] == {"done": 0, "total": 0, "percent": 0}


async def test_summary_includes_member_plans(
    client, db, auth_headers, other_headers, plan, other_user
):
    await add_session(db, plan["plan_id"])
    response = await client.get(f"{API}/summary", headers=other_headers)
    assert (await response.json())["plans"] == []

    await add_member(db, plan["plan_id"], other_user)
    body = await (await client.get(f"{API}/summary", headers=other_headers)).json()
    assert [(p["plan_id"], p["role"]) for p in body["plans"]] == [
        (plan["plan_id"], "viewer")
    ]
    assert body["overall"]["total"] == 1


async def test_progress_hidden_from_outsider(client, other_headers, plan):
    assert (await client.get(progress_url(plan), headers=other_headers)).status == 404
