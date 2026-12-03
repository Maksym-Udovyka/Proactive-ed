from datetime import date, datetime
from decimal import Decimal
from enum import Enum


class ItemType(str, Enum):
    """Що саме відмічено виконаним (progress.item_type)."""

    SESSION = "session"
    EVENT = "event"


class TaskStatus(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    POSTPONED = "postponed"


class GoalMetric(str, Enum):
    STUDY_HOURS = "study_hours"
    COMPLETED_SESSIONS = "completed_sessions"
    COMPLETED_TASKS = "completed_tasks"
    COMPLETION_PERCENT = "completion_percent"


class EventType(str, Enum):
    """Збігається з planning.event_type."""

    EXAM = "exam"
    TEST = "test"
    DEADLINE = "deadline"
    OTHER = "other"


# Ці події можна відмітити лише з їхньої дати; решту можна закрити заздалегідь.
DATE_LOCKED_EVENT_TYPES = frozenset({EventType.EXAM.value, EventType.TEST.value})

# Роль власника в плані (як у planning). Лише власник може щось змінювати.
OWNER_ROLE = "owner"

# Якщо в користувача вказано невідомий часовий пояс.
DEFAULT_TIMEZONE = "Europe/Kyiv"

# Обмеження полів (відповідають SQL-схемі).
TITLE_MAX_LENGTH = 200
DESCRIPTION_MAX_LENGTH = 2000
TARGET_VALUE_MAX = 1_000_000
ACTUAL_MINUTES_MAX = 1440


def serialize(record) -> dict:
    """Рядок із БД -> словник для JSON (дати в ISO-форматі, NUMERIC як число)."""
    result = {}
    for key, value in dict(record).items():
        if isinstance(value, (datetime, date)):
            value = value.isoformat()
        elif isinstance(value, Decimal):
            value = float(value)
        result[key] = value
    return result
