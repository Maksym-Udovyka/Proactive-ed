"""Объекты RabbitMQ, через которые приходят события planning."""

import aio_pika

EXCHANGE = "proactive_ed.events"
DEAD_EXCHANGE = "proactive_ed.dead"
QUEUE = "progress.planning-events"
DEAD_QUEUE = "progress.planning-events.dead"
PLAN_DELETED = "plan.deleted"
SESSION_DELETED = "session.deleted"
BINDINGS = (PLAN_DELETED, SESSION_DELETED)


async def declare_topology(channel):
    """Объявляет то же, что и planning, и возвращает очередь progress.

    Параметры должны совпадать с planning/app/core/messaging.py, иначе брокер
    отклонит объявление.
    """
    dead = await channel.declare_exchange(
        DEAD_EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True
    )
    dead_queue = await channel.declare_queue(DEAD_QUEUE, durable=True)
    await dead_queue.bind(dead, routing_key=QUEUE)

    events = await channel.declare_exchange(
        EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True
    )
    queue = await channel.declare_queue(
        QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": DEAD_EXCHANGE,
            "x-dead-letter-routing-key": QUEUE,
        },
    )
    for routing_key in BINDINGS:
        await queue.bind(events, routing_key=routing_key)
    return queue
