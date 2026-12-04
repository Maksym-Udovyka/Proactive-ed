"""Фоновая отправка событий из planning.outbox в RabbitMQ.

Доставка «хотя бы один раз»: при сбое между отправкой и отметкой событие
уйдёт повторно, поэтому получатель обязан быть идемпотентным.
"""

import asyncio
import logging

import aio_pika
import asyncpg

from app.core.messaging import build_message, declare_topology
from app.repository import outbox_repository

logger = logging.getLogger("planning.relay")

BATCH_SIZE = 100
POLL_SECONDS = 2.0
RETRY_SECONDS = 5.0
TIMEOUT_SECONDS = 10


async def publish_pending(pool: asyncpg.Pool, publish) -> int:
    """Отправляет до BATCH_SIZE событий по порядку, возвращает их число.

    Каждое событие в своей транзакции: ошибка отправки оставляет его
    неотправленным и не отменяет отметки предыдущих.
    """
    sent = 0
    while sent < BATCH_SIZE:
        async with pool.acquire() as conn, conn.transaction():
            row = await outbox_repository.lock_next_unpublished(conn)
            if row is None:
                break
            await publish(row)
            await outbox_repository.mark_published(conn, row["event_id"])
        sent += 1
    return sent


async def _publish_while_connected(pool, url: str, poll_seconds: float) -> None:
    connection = await aio_pika.connect(url, timeout=TIMEOUT_SECONDS)
    async with connection:
        # канал по умолчанию ждёт от брокера подтверждения каждой отправки
        channel = await connection.channel()
        exchange = await declare_topology(channel)
        logger.info("Connected to RabbitMQ")

        async def publish(row):
            # mandatory=False: на часть событий подписчиков пока нет
            await exchange.publish(
                build_message(row),
                routing_key=row["event_type"],
                mandatory=False,
                timeout=TIMEOUT_SECONDS,
            )

        while True:
            if await publish_pending(pool, publish) < BATCH_SIZE:
                await asyncio.sleep(poll_seconds)


async def run_relay(
    pool: asyncpg.Pool,
    url: str,
    poll_seconds: float = POLL_SECONDS,
    retry_seconds: float = RETRY_SECONDS,
) -> None:
    """Работает до отмены задачи; после любой ошибки подключается заново."""
    while True:
        try:
            await _publish_while_connected(pool, url, poll_seconds)
        except Exception as error:
            # только тип ошибки: в тексте может оказаться адрес с паролем
            logger.warning(
                "Event delivery failed (%s), retry in %s s",
                type(error).__name__,
                retry_seconds,
            )
        await asyncio.sleep(retry_seconds)
