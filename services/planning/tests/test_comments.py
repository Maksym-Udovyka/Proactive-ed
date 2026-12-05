import pytest

from conftest import API
from test_members import add_member


@pytest.fixture
async def targets(client, auth_headers, plan):
    """Адреса комментариев плана, занятия и события."""
    base = f"{API}/plans/{plan['plan_id']}"
    response = await client.post(
        f"{base}/sessions",
        json={
            "title": "Lecture",
            "activity_type": "lecture",
            "start_time": "2026-11-05T10:00:00+02:00",
            "duration_minutes": 60,
        },
        headers=auth_headers,
    )
    assert response.status == 201
    session = await response.json()
    response = await client.post(
        f"{base}/events",
        json={"title": "Exam", "event_type": "exam", "event_date": "2026-12-20"},
        headers=auth_headers,
    )
    assert response.status == 201
    event = await response.json()
    session_url = f"{API}/sessions/{session['study_session_id']}"
    event_url = f"{API}/events/{event['event_id']}"
    return {
        "plan": f"{base}/comments",
        "session": f"{session_url}/comments",
        "event": f"{event_url}/comments",
        "session_item": session_url,
    }


async def post(client, url, headers, body="Hello", **extra):
    return await client.post(url, json={"body": body, **extra}, headers=headers)


async def created(client, url, headers, body="Hello", **extra) -> dict:
    response = await post(client, url, headers, body, **extra)
    assert response.status == 201, await response.text()
    return await response.json()


async def listed(client, url, headers) -> list:
    response = await client.get(url, headers=headers)
    assert response.status == 200
    return await response.json()


def comment_url(comment: dict) -> str:
    return f"{API}/comments/{comment['comment_id']}"


# ---------- создание и список ----------

@pytest.mark.parametrize("kind", ["plan", "session", "event"])
async def test_commenter_writes_and_owner_sees(
    client, db, auth_headers, other_headers, plan, other_user, targets, kind
):
    await add_member(db, plan["plan_id"], other_user, "commenter")
    comment = await created(client, targets[kind], other_headers, "  Question  ")
    assert comment["body"] == "Question"
    assert comment["author_id"] == other_user
    assert comment["author_name"] == "Test"
    assert comment["author_is_owner"] is False
    assert comment["can_delete"] is True

    assert [c["body"] for c in await listed(client, targets[kind], auth_headers)] == [
        "Question"
    ]
    for other in {"plan", "session", "event"} - {kind}:
        assert await listed(client, targets[other], auth_headers) == []


async def test_viewer_reads_but_cannot_write(
    client, db, auth_headers, other_headers, plan, other_user, targets
):
    await add_member(db, plan["plan_id"], other_user, "viewer")
    await created(client, targets["plan"], auth_headers)
    body = await listed(client, targets["plan"], other_headers)
    assert body[0]["author_is_owner"] is True
    assert body[0]["can_delete"] is False
    for kind in ("plan", "session", "event"):
        assert (await post(client, targets[kind], other_headers)).status == 403


@pytest.mark.parametrize("kind", ["plan", "session", "event"])
async def test_outsider_gets_404(client, other_headers, targets, kind):
    assert (await client.get(targets[kind], headers=other_headers)).status == 404
    assert (await post(client, targets[kind], other_headers)).status == 404


async def test_requires_auth(client, targets):
    assert (await client.get(targets["plan"])).status == 401


async def test_rejects_invalid_data(client, auth_headers, targets):
    for payload in (
        {},
        {"body": ""},
        {"body": "   "},
        {"body": 5},
        {"body": "x" * 1001},
        {"body": "a\x00b"},
        {"body": "ok", "parent_id": "1"},
        {"body": "ok", "parent_id": True},
        {"body": "ok", "parent_id": 0},
        {"body": "ok", "parent_id": 10**12},
    ):
        response = await client.post(
            targets["plan"], json=payload, headers=auth_headers
        )
        assert response.status == 400, payload
    await created(client, targets["plan"], auth_headers, "x" * 1000)


# ---------- ответы ----------

async def test_owner_replies_to_commenter(
    client, db, auth_headers, other_headers, plan, other_user, targets
):
    await add_member(db, plan["plan_id"], other_user, "commenter")
    question = await created(client, targets["session"], other_headers)
    reply = await created(
        client, targets["session"], auth_headers, "Answer",
        parent_id=question["comment_id"],
    )
    assert reply["parent_id"] == question["comment_id"]
    assert len(await listed(client, targets["session"], other_headers)) == 2


async def test_commenter_cannot_reply(
    client, db, auth_headers, other_headers, plan, other_user, targets
):
    await add_member(db, plan["plan_id"], other_user, "commenter")
    comment = await created(client, targets["plan"], auth_headers)
    response = await post(
        client, targets["plan"], other_headers, parent_id=comment["comment_id"]
    )
    assert response.status == 403


async def test_reply_only_one_level_and_same_target(client, auth_headers, targets):
    comment = await created(client, targets["plan"], auth_headers)
    reply = await created(
        client, targets["plan"], auth_headers, parent_id=comment["comment_id"]
    )
    response = await post(
        client, targets["plan"], auth_headers, parent_id=reply["comment_id"]
    )
    assert response.status == 400
    response = await post(
        client, targets["event"], auth_headers, parent_id=comment["comment_id"]
    )
    assert response.status == 404


# ---------- удаление ----------

async def test_commenter_deletes_only_own(
    client, db, auth_headers, other_headers, plan, other_user, targets
):
    await add_member(db, plan["plan_id"], other_user, "commenter")
    foreign = await created(client, targets["plan"], auth_headers)
    own = await created(client, targets["plan"], other_headers)
    response = await client.delete(comment_url(foreign), headers=other_headers)
    assert response.status == 403
    response = await client.delete(comment_url(own), headers=other_headers)
    assert response.status == 204
    response = await client.delete(comment_url(own), headers=other_headers)
    assert response.status == 404


async def test_owner_deletes_any_with_replies(
    client, db, auth_headers, other_headers, plan, other_user, targets
):
    await add_member(db, plan["plan_id"], other_user, "commenter")
    question = await created(client, targets["plan"], other_headers)
    await created(
        client, targets["plan"], auth_headers, parent_id=question["comment_id"]
    )
    response = await client.delete(comment_url(question), headers=auth_headers)
    assert response.status == 204
    assert await listed(client, targets["plan"], auth_headers) == []


async def test_demoted_and_removed_member_cannot_delete(
    client, db, auth_headers, other_headers, plan, other_user, targets
):
    await add_member(db, plan["plan_id"], other_user, "commenter")
    comment = await created(client, targets["plan"], other_headers)
    await db.execute(
        "UPDATE planning.plan_members SET role = 'viewer' WHERE user_id = $1",
        other_user,
    )
    response = await client.delete(comment_url(comment), headers=other_headers)
    assert response.status == 403
    await db.execute(
        "DELETE FROM planning.plan_members WHERE user_id = $1", other_user
    )
    response = await client.delete(comment_url(comment), headers=other_headers)
    assert response.status == 404
    # комментарий остаётся, владелец может его удалить
    assert len(await listed(client, targets["plan"], auth_headers)) == 1
    response = await client.delete(comment_url(comment), headers=auth_headers)
    assert response.status == 204


async def test_comments_removed_with_session(client, db, auth_headers, targets):
    comment = await created(client, targets["session"], auth_headers)
    response = await client.delete(targets["session_item"], headers=auth_headers)
    assert response.status == 204
    assert (
        await db.fetchval(
            "SELECT count(*) FROM planning.comments WHERE comment_id = $1",
            comment["comment_id"],
        )
        == 0
    )
