import asyncio
import json

import asyncpg
import pytest

from app.core.config import get_settings
from app.core.consumer import process_message, run_consumer
from app.core.events import BadMessage, handle


@pytest.fixture
async def pool():
    pool = await asyncpg.create_pool(get_settings().database_url, min_size=1, max_size=2)
    yield pool
    await pool.close()


def body(event_type, **payload):
    return json.dumps({"event_type": event_type, "payload": payload}).encode()


async def add_task(db, user, plan_id, session_id=None):
    return await db.fetchval(
        "INSERT INTO progress.tasks (plan_id, study_session_id, title, created_by) "
        "VALUES ($1, $2, 'Task', $3) RETURNING task_id",
        plan_id,
        session_id,
        user,
    )


async def task_row(db, task_id):
    return await db.fetchrow(
        "SELECT study_session_id, deleted_at FROM progress.tasks WHERE task_id = $1",
        task_id,
    )


@pytest.fixture
async def other_plan_id(db, plan):
    """Идентификатор «другого плана»: внешних ключей на planning нет."""
    plan_id = 2_000_000_000 - plan["plan_id"]
    yield plan_id
    for table in ("tasks", "goals"):
        await db.execute(f"DELETE FROM progress.{table} WHERE plan_id = $1", plan_id)


async def test_plan_deleted(db, pool, user, plan, other_plan_id):
    plan_id = plan["plan_id"]
    task = await add_task(db, user, plan_id)
    other = await add_task(db, user, other_plan_id)
    personal = await add_task(db, user, None)
    goal = await db.fetchval(
        "INSERT INTO progress.goals (plan_id, title, metric, target_value) "
        "VALUES ($1, 'Goal', 'study_hours', 5) RETURNING goal_id",
        plan_id,
    )
    await db.execute(
        "INSERT INTO progress.completions "
        "(plan_id, item_type, item_id, title, item_kind, scheduled_date, completed_by) "
        "VALUES ($1, 'event', $2, 'Exam', 'exam', current_date, $3)",
        plan_id,
        other_plan_id,
        user,
    )

    await handle(pool, body("plan.deleted", plan_id=plan_id))
    first = (await task_row(db, task))["deleted_at"]
    await handle(pool, body("plan.deleted", plan_id=plan_id))

    assert first is not None
    assert (await task_row(db, task))["deleted_at"] == first  # повтор ничего не меняет
    assert (await task_row(db, other))["deleted_at"] is None
    assert (await task_row(db, personal))["deleted_at"] is None
    assert await db.fetchval(
        "SELECT deleted_at FROM progress.goals WHERE goal_id = $1", goal
    ) is not None
    assert await db.fetchval(
        "SELECT count(*) FROM progress.completions "
        "WHERE plan_id = $1 AND revoked_at IS NULL",
        plan_id,
    ) == 1


async def test_session_deleted(db, pool, user, plan):
    plan_id = plan["plan_id"]
    linked = await add_task(db, user, plan_id, session_id=10)
    another = await add_task(db, user, plan_id, session_id=11)

    for _ in range(2):
        await handle(pool, body("session.deleted", plan_id=plan_id, session_id=10))

    assert dict(await task_row(db, linked)) == {"study_session_id": None, "deleted_at": None}
    assert (await task_row(db, another))["study_session_id"] == 11


@pytest.mark.parametrize(
    "message",
    [
        b"not json",
        b"[]",
        b'{"event_type": "plan.deleted"}',
        body("plan.deleted"),
        body("plan.deleted", plan_id="1"),
        body("plan.deleted", plan_id=True),
        body("session.deleted", plan_id=1),
        body("event.deleted", plan_id=1, event_id=2),
    ],
)
async def test_bad_messages(message):
    with pytest.raises(BadMessage):
        await handle(None, message)


class FakeMessage:
    message_id = "1"

    def __init__(self, content):
        self.body = content
        self.outcome = None

    async def ack(self):
        self.outcome = "ack"

    async def nack(self, requeue):
        self.outcome = ("nack", requeue)

    async def reject(self, requeue):
        self.outcome = ("reject", requeue)


class BrokenPool:
    def __init__(self, error):
        self.error = error

    def acquire(self):
        raise self.error


async def test_processed_message_is_acknowledged(pool, plan):
    message = FakeMessage(body("plan.deleted", plan_id=plan["plan_id"]))
    await process_message(pool, message)
    assert message.outcome == "ack"


async def test_bad_message_goes_to_dead_letters():
    message = FakeMessage(b"not json")
    await process_message(None, message)
    assert message.outcome == ("reject", False)


@pytest.mark.parametrize(
    "error, outcome",
    [
        (ConnectionRefusedError(), ("nack", True)),
        (asyncpg.exceptions.CannotConnectNowError(), ("nack", True)),
        (RuntimeError("bug"), ("reject", False)),
    ],
)
async def test_failure_handling(error, outcome):
    message = FakeMessage(body("plan.deleted", plan_id=1))
    await process_message(BrokenPool(error), message, retry_seconds=0)
    assert message.outcome == outcome


async def test_consumer_survives_unavailable_broker(caplog):
    task = asyncio.create_task(
        run_consumer(None, "amqp://user:secret@127.0.0.1:1/", retry_seconds=0.05)
    )

    async def first_failure():
        while "Event subscription failed" not in caplog.text:
            await asyncio.sleep(0.05)

    # в Windows отказ в подключении приходит не сразу, а через пару секунд
    await asyncio.wait_for(first_failure(), timeout=30)
    assert not task.done()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert "secret" not in caplog.text
