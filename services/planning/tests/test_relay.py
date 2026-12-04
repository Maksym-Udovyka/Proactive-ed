import asyncio
import contextlib
import json

import pytest

from app.core.messaging import build_message
from app.core.relay import publish_pending, run_relay
from app.repository import outbox_repository


class OneConnectionPool:
    def __init__(self, conn):
        self.conn = conn

    @contextlib.asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest.fixture
async def pool(db):
    """Всё происходит в транзакции, которая откатывается: настоящие
    неотправленные события базы тест не отправит и не потеряет.
    """
    transaction = db.transaction()
    await transaction.start()
    await db.execute("DELETE FROM planning.outbox WHERE published_at IS NULL")
    yield OneConnectionPool(db)
    await transaction.rollback()


async def add_events(db, *plan_ids):
    for plan_id in plan_ids:
        await outbox_repository.add(
            db, outbox_repository.PLAN_DELETED, {"plan_id": plan_id}
        )


async def pending(db):
    rows = await db.fetch(
        "SELECT payload FROM planning.outbox "
        "WHERE published_at IS NULL ORDER BY event_id"
    )
    return [json.loads(row["payload"])["plan_id"] for row in rows]


async def test_publishes_in_order_once(db, pool):
    await add_events(db, 1, 2, 3)
    sent = []

    async def publish(row):
        sent.append(json.loads(row["payload"])["plan_id"])

    assert await publish_pending(pool, publish) == 3
    assert await publish_pending(pool, publish) == 0
    assert sent == [1, 2, 3]
    assert await pending(db) == []


async def test_failed_event_stays_pending(db, pool):
    await add_events(db, 1, 2, 3)

    async def publish(row):
        if json.loads(row["payload"])["plan_id"] == 2:
            raise ConnectionError("broker is down")

    with pytest.raises(ConnectionError):
        await publish_pending(pool, publish)
    assert await pending(db) == [2, 3]


async def test_message_format(db, pool):
    await add_events(db, 7)
    row = await outbox_repository.lock_next_unpublished(db)
    message = build_message(row)
    body = json.loads(message.body)
    assert body["event_id"] == row["event_id"]
    assert body["event_type"] == "plan.deleted"
    assert body["payload"] == {"plan_id": 7}
    assert body["occurred_at"] == row["created_at"].isoformat()
    assert message.message_id == str(row["event_id"])
    assert message.delivery_mode == 2  # сохраняется на диск брокера


async def test_relay_survives_unavailable_broker(caplog):
    task = asyncio.create_task(
        run_relay(None, "amqp://user:secret@127.0.0.1:1/", retry_seconds=0.05)
    )

    async def first_failure():
        while "Event delivery failed" not in caplog.text:
            await asyncio.sleep(0.05)

    # в Windows отказ в подключении приходит не сразу, а через пару секунд
    await asyncio.wait_for(first_failure(), timeout=30)
    assert not task.done()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert "secret" not in caplog.text
