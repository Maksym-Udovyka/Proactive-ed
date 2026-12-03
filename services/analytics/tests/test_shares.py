import json
from datetime import datetime

import pytest

from conftest import API, ZONE, add_goal, add_plan, add_session, add_task, at, report

SHARES = f"{API}/shares"


def today() -> str:
    return datetime.now(ZONE).date().isoformat()


async def create(client, headers, **body) -> dict:
    response = await client.post(SHARES, json=body, headers=headers)
    assert response.status == 201, await response.text()
    return await response.json()


async def open_share(client, headers, token: str):
    return await client.get(f"{API}/shared/{token}", headers=headers)


async def test_create_list_revoke(client, auth_headers):
    share = await create(client, auth_headers)
    assert (share["period"], share["plan_id"], share["include_personal"]) == (
        "week", None, False,
    )
    assert len(share["token"]) >= 32
    lifetime = datetime.fromisoformat(share["expires_at"]) - datetime.fromisoformat(
        share["created_at"]
    )
    assert lifetime.days == 30
    listed = await report(client, auth_headers, "shares")
    assert [item["share_id"] for item in listed] == [share["share_id"]]

    url = f"{SHARES}/{share['share_id']}"
    assert (await client.delete(url, headers=auth_headers)).status == 204
    assert (await client.delete(url, headers=auth_headers)).status == 404
    assert await report(client, auth_headers, "shares") == []
    assert (await open_share(client, auth_headers, share["token"])).status == 410


async def test_expired_link(client, db, auth_headers):
    share = await create(client, auth_headers)
    await db.execute(
        "UPDATE analytics.shares SET expires_at = now() - interval '1 second' "
        "WHERE share_id = $1",
        share["share_id"],
    )
    assert (await open_share(client, auth_headers, share["token"])).status == 410
    assert await report(client, auth_headers, "shares") == []


async def test_recipient_sees_numbers_without_task_titles(
    client, db, auth_headers, other_headers, user, plan
):
    await add_session(db, plan, at(today()), 60)
    task_id = await add_task(db, user, plan, due="2020-01-01")
    await db.execute(
        "UPDATE progress.tasks SET title = 'SecretTask' WHERE task_id = $1", task_id
    )
    goal_id = await add_goal(db, plan, "study_hours", 5)
    await db.execute(
        "UPDATE progress.goals SET title = 'SecretGoal' WHERE goal_id = $1", goal_id
    )
    share = await create(client, auth_headers, period="all")

    response = await open_share(client, other_headers, share["token"])
    assert response.status == 200
    body = await response.json()
    assert body["owner_name"] == "Test"
    assert body["time"]["planned_minutes"] == 60
    assert body["goals"][0]["target_value"] == 5
    assert len(body["weeks"]) == 8
    assert "Secret" not in json.dumps(body)
    assert "token" not in body


@pytest.mark.parametrize("include, minutes", [(False, 0), (True, 25)])
async def test_personal_tasks_only_when_included(
    client, db, auth_headers, other_headers, user, include, minutes
):
    await add_task(db, user, done_at=at(today(), 0), minutes=25)
    share = await create(client, auth_headers, include_personal=include)
    body = await (await open_share(client, other_headers, share["token"])).json()
    assert body["time"]["actual_minutes"] == minutes
    assert body["execution"]["tasks"]["total"] == int(include)
    assert body["streaks"]["current"] == int(include)
    assert ("personal_task_minutes" in body["time"]) is include


async def test_plan_share(client, db, auth_headers, other_headers, user, plan):
    await add_plan(db, user, "Hidden")
    share = await create(client, auth_headers, plan_id=plan, period="month")
    body = await (await open_share(client, other_headers, share["token"])).json()
    assert body["plan_title"] == "Plan"
    assert [row["plan_id"] for row in body["time"]["by_plan"]] == [plan]

    await db.execute("DELETE FROM planning.plans WHERE plan_id = $1", plan)
    assert (await open_share(client, other_headers, share["token"])).status == 404


async def test_cannot_share_foreign_plan_or_revoke_foreign_link(
    client, db, auth_headers, other_headers, other_user
):
    foreign = await add_plan(db, other_user)
    response = await client.post(SHARES, json={"plan_id": foreign}, headers=auth_headers)
    assert response.status == 404
    share = await create(client, other_headers)
    url = f"{SHARES}/{share['share_id']}"
    assert (await client.delete(url, headers=auth_headers)).status == 404
    assert await report(client, auth_headers, "shares") == []


@pytest.mark.parametrize(
    "body",
    [
        [],
        {"period": "day"},
        {"period": None},
        {"plan_id": "1"},
        {"plan_id": True},
        {"plan_id": 0},
        {"include_personal": "yes"},
        {"plan_id": 1, "include_personal": True},
    ],
)
async def test_invalid_body(client, auth_headers, body):
    response = await client.post(SHARES, json=body, headers=auth_headers)
    assert response.status == 400


async def test_not_json_and_unknown_token(client, auth_headers):
    response = await client.post(SHARES, data="x", headers=auth_headers)
    assert response.status == 400
    assert (await open_share(client, auth_headers, "unknown")).status == 404


async def test_link_requires_login(client, auth_headers):
    share = await create(client, auth_headers)
    assert (await client.get(f"{API}/shared/{share['token']}")).status == 401
