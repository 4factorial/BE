from datetime import UTC, date, datetime

import pytest

from app.core.clock import KST
from app.services.notice_service import is_application_open, parse_posted_date

START = datetime(2026, 12, 10, tzinfo=KST)
END = datetime(2026, 12, 18, tzinfo=KST)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 9, 23, 59, 59, tzinfo=KST), False),
        (datetime(2026, 12, 10, 0, 0, tzinfo=KST), True),
        (datetime(2026, 12, 18, 23, 59, 59, tzinfo=KST), True),
        (datetime(2026, 12, 19, 0, 0, tzinfo=KST), False),
        (datetime(2026, 12, 18, 14, 59, 59, tzinfo=UTC), True),
        (datetime(2026, 12, 18, 15, 0, tzinfo=UTC), False),
    ],
)
def test_date_only_deadline_is_open_until_end_of_day(now, expected):
    assert is_application_open(START, END, False, now) is expected


@pytest.mark.parametrize(("minute", "expected"), [(0, True), (1, False)])
def test_deadline_with_time(minute, expected):
    end = datetime(2026, 12, 18, 17, 0, tzinfo=KST)
    now = datetime(2026, 12, 18, 17, minute, tzinfo=KST)

    assert is_application_open(START, end, True, now) is expected


def test_unknown_deadline():
    assert is_application_open(START, None, False, datetime(2026, 12, 11, tzinfo=KST)) is None
    assert is_application_open(None, None, False, datetime(2026, 12, 11, tzinfo=KST)) is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-01", date(2026, 12, 1)),
        ("2026.12.01 13:20", date(2026, 12, 1)),
        ("2026-13-01", None),
        ("어제", None),
        (None, None),
    ],
)
def test_parse_posted_date(value, expected):
    assert parse_posted_date(value) == expected
