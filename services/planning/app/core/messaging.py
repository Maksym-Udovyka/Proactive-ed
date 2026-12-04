"""Имена объектов RabbitMQ и формат сообщений planning."""

import json

import aio_pika

from app.repository import outbox_repository

EXCHANGE = "proactive_ed.events"
DEAD_EXCHANGE = "proactive_ed.dead"
PROGRESS_QUEUE = "progress.planning-events"
PROGRESS_DEAD_QUEUE = "progress.planning-events.dead"
PROGRESS_BINDINGS = (
    outbox_repository.PLAN_DELETED,
    outbox_repository.SESSION_DELETED,
)


async def declare_topology(channel):
    """Создаёт обменники и очереди (повторный вызов ничего не меняет).

    Очередь progress объявляется уже здесь, иначе события, отправленные до
    первого запуска получателя, пропали бы. Параметры очереди в progress
    должны совпадать с этими, иначе брокер отклонит объявление.
    """
    dead = await channel.declare_exchange(
        DEAD_EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True
    )
    dead_queue = await channel.declare_queue(PROGRESS_DEAD_QUEUE, durable=True)
    await dead_queue.bind(dead, routing_key=PROGRESS_QUEUE)

    events = await channel.declare_exchange(
        EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
    )
    queue = await channel.declare_queue(
        PROGRESS_QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": DEAD_EXCHANGE,
            "x-dead-letter-routing-key": PROGRESS_QUEUE,
        },
    )
    for routing_key in PROGRESS_BINDINGS:
        await queue.bind(events, routing_key=routing_key)
    return events


def build_message(row) -> aio_pika.Message:
    """Сообщение из строки planning.outbox."""
    body = {
        "event_id": row["event_id"],
        "event_type": row["event_type"],
        "occurred_at": row["created_at"].isoformat(),
        "payload": json.loads(row["payload"]),
    }
    return aio_pika.Message(
        body=json.dumps(body).encode(),
        content_type="application/json",
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        message_id=str(row["event_id"]),
        type=row["event_type"],
    )
