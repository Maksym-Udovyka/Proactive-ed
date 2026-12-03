from datetime import date

import pytest

from app.core.errors import ValidationError
from app.core.periods import get_zone, parse_period

ZONE = get_zone("Europe/Kyiv")


@pytest.mark.parametrize(
    "query, start, end",
    [
        ({"period": "day", "date": "2026-03-04"}, date(2026, 3, 4), date(2026, 3, 4)),
        ({"date": "2026-03-04"}, date(2026, 3, 2), date(2026, 3, 8)),
        ({"period": "month", "date": "2028-02-10"}, date(2028, 2, 1), date(2028, 2, 29)),
        (
            {"period": "custom", "from": "2026-01-05", "to": "2026-02-01"},
            date(2026, 1, 5), date(2026, 2, 1),
        ),
        ({"period": "all"}, None, None),
    ],
)
def test_boundaries(query, start, end):
    period = parse_period(query, ZONE)
    assert (period.start, period.end) == (start, end)


@pytest.mark.parametrize(
    "query",
    [
        {"period": "year"},
        {"date": "tomorrow"},
        {"date": "9999-12-31"},
        {"period": "custom", "from": "2026-01-01"},
        {"period": "custom", "from": "2026-02-01", "to": "2026-01-01"},
        {"period": "custom", "from": "2025-01-01", "to": "2026-12-31"},
    ],
)
def test_invalid(query):
    with pytest.raises(ValidationError):
        parse_period(query, ZONE)


def test_unknown_timezone_falls_back():
    assert get_zone("Nowhere/City").key == "Europe/Kyiv"
