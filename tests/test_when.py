from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
from app.conf import When
from app.when import due, period, title

Z = ZoneInfo("Africa/Lusaka"); at = lambda *x: datetime(*x, tzinfo=Z); DAY, WEEK, MONTH = When("day", (7, 0)), When("week", (7, 0), 0), When("month", (7, 0), 1)


@pytest.mark.parametrize("w, now, want", [(DAY, at(2027, 1, 1, 7), at(2027, 1, 1, 7)), (DAY, at(2027, 1, 1, 6, 59), at(2026, 12, 31, 7)), (WEEK, at(2027, 1, 4, 7), at(2027, 1, 4, 7)), (WEEK, at(2027, 1, 4, 6), at(2026, 12, 28, 7)), (WEEK, at(2027, 1, 3, 23), at(2026, 12, 28, 7)), (MONTH, at(2027, 1, 1, 8), at(2027, 1, 1, 7)), (MONTH, at(2027, 1, 1, 6), at(2026, 12, 1, 7)), (When("month", (7, 0), 28), at(2027, 3, 5), at(2027, 2, 28, 7))])
def test_due(w, now, want): assert due(w, now) == want


def test_due_is_always_past_and_near():
    t = at(2026, 12, 1)
    for _ in range(2000):
        for w, most in ((DAY, 1), (WEEK, 7), (MONTH, 31)): d = due(w, t); assert d <= t < d + timedelta(most)
        t += timedelta(minutes=97)


@pytest.mark.parametrize("w, d, days, name", [(DAY, at(2027, 1, 1, 7), (date(2026, 12, 31), date(2027, 1, 1), date(2026, 12, 30)), "Thursday 31 December 2026"), (WEEK, at(2027, 1, 4, 7), (date(2026, 12, 28), date(2027, 1, 4), date(2026, 12, 21)), "28 December 2026 to 3 January 2027"), (MONTH, at(2027, 1, 1, 7), (date(2026, 12, 1), date(2027, 1, 1), date(2026, 11, 1)), "December 2026"), (WEEK, at(2027, 2, 1, 7), (date(2027, 1, 25), date(2027, 2, 1), date(2027, 1, 18)), "25 to 31 January 2027"), (WEEK, at(2027, 2, 4, 7), (date(2027, 1, 28), date(2027, 2, 4), date(2027, 1, 21)), "28 January to 3 February 2027")])
def test_period(w, d, days, name): assert period(w, d) == days and title(w, *days[:2]) == name
