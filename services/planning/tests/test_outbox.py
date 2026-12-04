import json

import pytest

from app.repository import outbox_repository

API = "/api/planning/v1"

SESSION = {
    "title": "Math lecture",
    "activity_type": "lecture",
    "start_time": "2026-11-06T10:00:00+02:00",
    "duration_minutes": 90,
}
EVENT = {"title": "Exam", "event_type": "exam", "event_date": "2026-12-20"}


async def outbox_rows(db, plan_id):
    rows = await db.fetch(
        """
        SELECT event_type, payload FROM planning.outbox
        WHERE (payload->>'plan_id')::int = $1 ORDER BY event_id
        """,
        plan_id,
    )
    return [(row["event_type"], json.loads(row["payload"])) for row in rows]


@pytest.fixture
async def plan_id(db, plan):
    yield plan["plan_id"]
    await db.execute(
        "DELETE FROM planning.outbox WHERE (payload->>'plan_id')::int = $1",
        plan["plan_id"],
    )


async def create(client, headers, plan_id, kind, payload):
    response = await client.post(
        f"{API}/plans/{plan_id}/{kind}", json=payload, headers=headers
    )
    assert response.status == 201
    return await response.json()


async def test_delete_plan_writes_one_event(client, db, plan_id, auth_headers):
    await create(client, auth_headers, plan_id, "sessions", SESSION)
    response = await client.delete(f"{API}/plans/{plan_id}", headers=auth_headers)
    assert response.status == 204
    assert await outbox_rows(db, plan_id) == [
        ("plan.deleted", {"plan_id": plan_id})
    ]


async def test_delete_session_writes_event(client, db, plan_id, auth_headers):
    session = await create(client, auth_headers, plan_id, "sessions", SESSION)
    session_id = session["study_session_id"]
    url = f"{API}/sessions/{session_id}"
    assert (await client.delete(url, headers=auth_headers)).status == 204
    # повторное удаление не создаёт второго события
    assert (await client.delete(url, headers=auth_headers)).status == 404
    assert await outbox_rows(db, plan_id) == [
        ("session.deleted", {"plan_id": plan_id, "session_id": session_id})
    ]


async def test_delete_event_writes_event(client, db, plan_id, auth_headers):
    event = await create(client, auth_headers, plan_id, "events", EVENT)
    event_id = event["event_id"]
    response = await client.delete(f"{API}/events/{event_id}", headers=auth_headers)
    assert response.status == 204
    assert await outbox_rows(db, plan_id) == [
        ("event.deleted", {"plan_id": plan_id, "event_id": event_id})
    ]


async def test_forbidden_delete_writes_nothing(client, db, plan_id, other_headers):
    response = await client.delete(f"{API}/plans/{plan_id}", headers=other_headers)
    assert response.status == 404
    assert await outbox_rows(db, plan_id) == []


async def test_plan_stays_if_event_cannot_be_written(
    client, db, plan_id, auth_headers, monkeypatch
):
    async def broken(*args):
        raise RuntimeError("outbox is unavailable")

    monkeypatch.setattr(outbox_repository, "add", broken)
    response = await client.delete(f"{API}/plans/{plan_id}", headers=auth_headers)
    assert response.status == 500
    assert await db.fetchval(
        "SELECT count(*) FROM planning.plans WHERE plan_id = $1", plan_id
    ) == 1
