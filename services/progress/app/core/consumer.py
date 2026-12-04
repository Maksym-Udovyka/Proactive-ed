"""Получение событий planning из RabbitMQ.

Сообщение подтверждается только после обработки. Если недоступна база, оно
возвращается в очередь; если обработать его нельзя, уходит в очередь
недоставленных.
"""

import asyncio
import logging

import aio_pika
import asyncpg

from app.core.events import BadMessage, handle
from app.core.messaging import declare_topology

logger = logging.getLogger("progress.consumer")

RETRY_SECONDS = 5.0
TIMEOUT_SECONDS = 10

# временные сбои: повтор той же операции позже может пройти
TRANSIENT_ERRORS = (
    OSError,
    TimeoutError,
    asyncpg.InterfaceError,
    asyncpg.PostgresConnectionError,
    asyncpg.exceptions.OperatorInterventionError,
    asyncpg.exceptions.TooManyConnectionsError,
    asyncpg.exceptions.TransactionRollbackError,
)


async def process_message(pool, message, retry_seconds: float = RETRY_SECONDS) -> None:
    try:
        await handle(pool, message.body)
    except TRANSIENT_ERRORS as error:
        logger.warning(
            "Event %s postponed (%s)", message.message_id, type(error).__name__
        )
        await asyncio.sleep(retry_seconds)
        await message.nack(requeue=True)
    except BadMessage as error:
        logger.error("Event %s rejected: %s", message.message_id, error)
        await message.reject(requeue=False)
    except Exception:
        logger.exception("Event %s failed", message.message_id)
        await message.reject(requeue=False)
    else:
        await message.ack()


async def _consume_while_connected(pool, url: str) -> None:
    connection = await aio_pika.connect(url, timeout=TIMEOUT_SECONDS)
    async with connection:
        channel = await connection.channel()
        # по одному сообщению: события обрабатываются по порядку
        await channel.set_qos(prefetch_count=1)
        queue = await declare_topology(channel)

        async def on_message(message):
            await process_message(pool, message)

        await queue.consume(on_message)
        logger.info("Waiting for planning events")
        while not (connection.is_closed or channel.is_closed):
            await asyncio.sleep(1)
        raise ConnectionError("connection to the broker is closed")


async def run_consumer(
    pool: asyncpg.Pool, url: str, retry_seconds: float = RETRY_SECONDS
) -> None:
    """Работает до отмены задачи; после любой ошибки подключается заново."""
    while True:
        try:
            await _consume_while_connected(pool, url)
        except Exception as error:
            # только тип ошибки: в тексте может оказаться адрес с паролем
            logger.warning(
                "Event subscription failed (%s), retry in %s s",
                type(error).__name__,
                retry_seconds,
            )
        await asyncio.sleep(retry_seconds)
