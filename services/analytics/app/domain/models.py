from datetime import timedelta
from enum import Enum


class PeriodType(str, Enum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    ALL = "all"
    CUSTOM = "custom"


# Значення з planning.activity_type
ACTIVITY_TYPES = ("lecture", "practice", "reading", "self_study", "exam_prep")

# Подія цього типу є дедлайном (planning.event_type)
DEADLINE_EVENT_TYPE = "deadline"

# Якщо в користувача вказано невідомий часовий пояс.
DEFAULT_TIMEZONE = "Europe/Kyiv"

# Найдовший довільний період, днів.
MAX_CUSTOM_DAYS = 366

# Посилання на статистику (analytics.shares)
SHARE_PERIODS = ("week", "month", "all")
SHARE_LIFETIME = timedelta(days=30)
SHARE_TOKEN_BYTES = 24

DEFAULT_WEEKS = 8
MAX_WEEKS = 52

# Пороги для проблемних напрямів і рекомендацій
LOW_PERCENT = 60            # виконано менше цього відсотка: відставання
MIN_ITEMS = 3               # менше елементів: замало даних для висновку
TIME_RATIO = 0.7            # факт менший за таку частку плану: нестача часу
MIN_PLANNED_MINUTES = 120
POSTPONED_LIMIT = 3
INACTIVE_DAYS = 7
PACE_WINDOW_DAYS = 28       # за цей час рахується поточний темп до цілі
MAX_OVERDUE_LISTED = 20
