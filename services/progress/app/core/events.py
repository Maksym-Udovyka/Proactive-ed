"""Разбор и обработка событий planning."""

import json
import logging

import asyncpg

from app.core.messaging import PLAN_DELETED, SESSION_DELETED
from app.repository import cleanup_repository

logger = logging.getLogger("progress.events")

MAX_ID = 2**31 - 1


class BadMessage(Exception):
    """Сообщение, которое не получится обработать и при повторе."""


def _id(payload: dict, name: str) -> int:
    value = payload.get(name)
    if type(value) is not int or not 1 <= value <= MAX_ID:
        raise BadMessage(f"payload.{name} must be a positive integer")
    return value


def parse(body: bytes) -> tuple[str, dict]:
    try:
        data = json.loads(body)
    except ValueError:
        raise BadMessage("body is not JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("payload"), dict):
        raise BadMessage("body must be an object with a payload object")
    return data.get("event_type"), data["payload"]


async def handle(pool: asyncpg.Pool, body: bytes) -> None:
    event_type, payload = parse(body)
    if event_type == PLAN_DELETED:
        plan_id = _id(payload, "plan_id")
        tasks, goals = await cleanup_repository.delete_plan_data(pool, plan_id)
        logger.info("Plan %s deleted: %s tasks, %s goals", plan_id, tasks, goals)
    elif event_type == SESSION_DELETED:
        plan_id = _id(payload, "plan_id")
        session_id = _id(payload, "session_id")
        tasks = await cleanup_repository.unlink_session(pool, plan_id, session_id)
        logger.info("Session %s deleted: %s tasks unlinked", session_id, tasks)
    else:
        raise BadMessage("unknown event_type")
