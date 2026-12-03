from datetime import timedelta

import pytest

from conftest import API, add_event, add_member, add_session, today


def session_url(session_id: int) -> str:
    return f"{API}/sessions/{session_id}/completion"


def event_url(event_id: int) -> str:
    return f"{API}/events/{event_id}/completion"


# ---------- занятия ----------

async def test_owner_marks_started_session(client, db, auth_headers, plan, user):
    session_id = await add_session(db, plan["plan_id"], minutes=45)
    response = await client.post(session_url(session_id), headers=auth_headers)
    assert response.status == 201
    body = await response.json()
    assert body["planned_minutes"] == 45
    assert body["item_kind"] == "lecture"
    assert body["completed_by"] == user
    assert body["revoked_at"] is None


async def test_future_session_cannot_be_marked(client, db, auth_headers, plan):
    session_id = await add_session(db, plan["plan_id"], starts_in_hours=24)
    response = await client.post(session_url(session_id), headers=auth_headers)
    assert response.status == 409
    state = await (await client.get(session_url(session_id), headers=auth_headers)).json()
    assert state["available"] is False


async def test_second_mark_conflicts(client, db, auth_headers, plan):
    session_id = await add_session(db, plan["plan_id"])
    await client.post(session_url(session_id), headers=auth_headers)
    response = await client.post(session_url(session_id), headers=auth_headers)
    assert response.status == 409


async def test_unmark_keeps_history_and_allows_new_mark(
    client, db, auth_headers, plan
):
    url = session_url(await add_session(db, plan["plan_id"]))
    await client.post(url, headers=auth_headers)
    assert (await client.delete(url, headers=auth_headers)).status == 204
    assert (await client.delete(url, headers=auth_headers)).status == 404
    assert (await client.post(url, headers=auth_headers)).status == 201

    response = await client.get(
        f"{API}/plans/{plan['plan_id']}/history", headers=auth_headers
    )
    history = await response.json()
    assert [item["revoked_at"] is None for item in history] == [True, False]


async def test_history_survives_session_deletion(client, db, auth_headers, plan):
    session_id = await add_session(db, plan["plan_id"])
    await client.post(session_url(session_id), headers=auth_headers)
    await db.execute(
        "DELETE FROM planning.study_sessions WHERE study_session_id = $1", session_id
    )
    response = await client.get(
        f"{API}/plans/{plan['plan_id']}/history", headers=auth_headers
    )
    assert [item["title"] for item in await response.json()] == ["Test session"]
    assert (await client.get(session_url(session_id), headers=auth_headers)).status == 404


# ---------- права ----------

@pytest.mark.parametrize("role", ["viewer", "commenter"])
async def test_member_reads_but_cannot_change(
    client, db, auth_headers, other_headers, plan, other_user, role
):
    await add_member(db, plan["plan_id"], other_user, role)
    url = session_url(await add_session(db, plan["plan_id"]))
    assert (await client.post(url, headers=other_headers)).status == 403
    await client.post(url, headers=auth_headers)
    assert (await client.delete(url, headers=other_headers)).status == 403

    response = await client.get(url, headers=other_headers)
    assert response.status == 200
    body = await response.json()
    assert body["completed"] is True
    assert body["can_edit"] is False


async def test_outsider_sees_nothing(client, db, other_headers, plan):
    url = session_url(await add_session(db, plan["plan_id"]))
    assert (await client.get(url, headers=other_headers)).status == 404
    assert (await client.post(url, headers=other_headers)).status == 404
    response = await client.get(
        f"{API}/plans/{plan['plan_id']}/history", headers=other_headers
    )
    assert response.status == 404


async def test_requires_auth(client, db, plan):
    url = session_url(await add_session(db, plan["plan_id"]))
    assert (await client.post(url)).status == 401


async def test_health_is_public(client):
    assert (await client.get(f"{API}/health")).status == 200


# ---------- события ----------

@pytest.mark.parametrize(
    "event_type, days, status",
    [
        ("exam", 2, 409),
        ("test", 2, 409),
        ("exam", 0, 201),
        ("test", -2, 201),
        ("deadline", 2, 201),
        ("other", 2, 201),
    ],
)
async def test_event_date_rule(
    client, db, auth_headers, plan, event_type, days, status
):
    event_id = await add_event(
        db, plan["plan_id"], event_type, today() + timedelta(days=days)
    )
    response = await client.post(event_url(event_id), headers=auth_headers)
    assert response.status == status


async def test_event_date_uses_owner_timezone(client, db, auth_headers, plan, user):
    zone = "Pacific/Kiritimati"  # UTC+14: «сегодня» наступает раньше всех
    await db.execute(
        "UPDATE auth.users SET timezone = $2 WHERE user_id = $1", user, zone
    )
    event_id = await add_event(db, plan["plan_id"], "exam", today(zone))
    response = await client.post(event_url(event_id), headers=auth_headers)
    assert response.status == 201
    assert (await response.json())["scheduled_date"] == today(zone).isoformat()


async def test_unknown_timezone_falls_back(client, db, auth_headers, plan, user):
    await db.execute(
        "UPDATE auth.users SET timezone = 'Bad/Zone' WHERE user_id = $1", user
    )
    event_id = await add_event(db, plan["plan_id"], "exam")
    response = await client.post(event_url(event_id), headers=auth_headers)
    assert response.status == 201


async def test_huge_id_is_not_found(client, auth_headers):
    response = await client.post(session_url(99999999999), headers=auth_headers)
    assert response.status == 404
