from datetime import timedelta

import pytest

from conftest import API, add_member, add_session, today


def goals_url(plan: dict) -> str:
    return f"{API}/plans/{plan['plan_id']}/goals"


async def create_goal(client, headers, plan, **fields) -> dict:
    body = {"title": "Goal", "metric": "study_hours", "target_value": 2, **fields}
    response = await client.post(goals_url(plan), json=body, headers=headers)
    assert response.status == 201
    return await response.json()


async def test_goal_compares_current_value(client, db, auth_headers, plan):
    goal = await create_goal(client, auth_headers, plan)
    assert (goal["current_value"], goal["state"]) == (0, "in_progress")

    session_id = await add_session(db, plan["plan_id"], minutes=90)
    await client.post(f"{API}/sessions/{session_id}/completion", headers=auth_headers)
    body = await (await client.get(goals_url(plan), headers=auth_headers)).json()
    assert body[0]["current_value"] == 1.5
    assert body[0]["percent"] == 75.0


@pytest.mark.parametrize(
    "metric", ["completed_sessions", "completed_tasks", "completion_percent"]
)
async def test_goal_achieved(client, db, auth_headers, plan, metric):
    if metric == "completed_tasks":
        await client.post(
            f"{API}/plans/{plan['plan_id']}/tasks",
            json={"title": "t", "status": "done"},
            headers=auth_headers,
        )
    else:
        session_id = await add_session(db, plan["plan_id"])
        await client.post(
            f"{API}/sessions/{session_id}/completion", headers=auth_headers
        )
    target = 100 if metric == "completion_percent" else 1
    goal = await create_goal(
        client, auth_headers, plan, metric=metric, target_value=target
    )
    assert goal["state"] == "achieved"
    assert goal["percent"] == 100


async def test_overdue_goal(client, auth_headers, plan):
    yesterday = (today() - timedelta(days=1)).isoformat()
    goal = await create_goal(client, auth_headers, plan, deadline=yesterday)
    assert goal["state"] == "overdue"


@pytest.mark.parametrize(
    "patch",
    [
        {"target_value": 0},
        {"target_value": 0.001},
        {"target_value": "5"},
        {"target_value": True},
        {"metric": "unknown"},
        {"deadline": 5},
        {"metric": "completion_percent", "target_value": 101},
    ],
)
async def test_invalid_goal_update(client, auth_headers, plan, patch):
    goal = await create_goal(client, auth_headers, plan)
    response = await client.patch(
        f"{API}/goals/{goal['goal_id']}", json=patch, headers=auth_headers
    )
    assert response.status == 400


@pytest.mark.parametrize("raw", ["NaN", "Infinity"])
async def test_non_finite_target(client, auth_headers, plan, raw):
    response = await client.post(
        goals_url(plan),
        data=f'{{"title": "g", "metric": "study_hours", "target_value": {raw}}}',
        headers=auth_headers,
    )
    assert response.status == 400


async def test_update_and_delete(client, auth_headers, plan):
    goal = await create_goal(client, auth_headers, plan)
    url = f"{API}/goals/{goal['goal_id']}"
    response = await client.patch(url, json={"target_value": 5}, headers=auth_headers)
    assert (await response.json())["target_value"] == 5
    assert (await client.delete(url, headers=auth_headers)).status == 204
    assert (await client.get(url, headers=auth_headers)).status == 404


async def test_member_reads_only(
    client, db, auth_headers, other_headers, plan, other_user
):
    goal = await create_goal(client, auth_headers, plan)
    await add_member(db, plan["plan_id"], other_user)
    url = f"{API}/goals/{goal['goal_id']}"
    assert (await client.get(url, headers=other_headers)).status == 200
    assert (await client.delete(url, headers=other_headers)).status == 403
    response = await client.post(goals_url(plan), json={}, headers=other_headers)
    assert response.status == 403


async def test_outsider_sees_nothing(client, other_headers, plan):
    assert (await client.get(goals_url(plan), headers=other_headers)).status == 404
