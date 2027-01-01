"""Which report is due, and which days it covers."""
from datetime import date, datetime, timedelta
from .conf import When


def month(d: date, n: int) -> date: k = d.year * 12 + d.month - 1 + n; return date(k // 12, k % 12 + 1, 1)


def due(w: When, now: datetime) -> datetime:
    """The last time it should have run, up to now. If the computer was off for a week, a daily report is made once, not seven times."""
    at = lambda d: datetime(d.year, d.month, d.day, *w.at, tzinfo=now.tzinfo); d = now.date()
    if w.every == "month": x = at(month(d, 0).replace(day=w.day)); return x if x <= now else at(month(d, -1).replace(day=w.day))
    if w.every == "week": d -= timedelta((d.weekday() - w.day) % 7)
    return at(d) if at(d) <= now else at(d - timedelta(7 if w.every == "week" else 1))


def period(w: When, at: datetime) -> tuple[date, date, date]:
    """First day, the day after the last, and the first day of the period before. Only full days: a daily report shows yesterday."""
    d = at.date()
    if w.every == "month": return month(d, -1), month(d, 0), month(d, -2)
    n = 7 if w.every == "week" else 1; return d - timedelta(n), d, d - timedelta(2 * n)


def title(w: When, a: date, b: date) -> str:
    last = b - timedelta(1)
    if w.every == "day": return f"{a:%A} {a.day} {a:%B %Y}"
    if w.every == "month": return f"{a:%B %Y}"
    return f"{a.day} {f'{a:%B %Y} ' if a.year != last.year else f'{a:%B} ' if a.month != last.month else ''}to {last.day} {last:%B %Y}"
