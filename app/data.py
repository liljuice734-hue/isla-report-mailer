"""Asks the questions. The database is opened for reading only, so a report can't change it."""
import csv, io, sqlite3, time
from datetime import date, datetime, timedelta
from pathlib import Path
from .conf import Report
from .when import period


class NotReady(Exception): "The report can't be made now. The text says why."


def table(db: sqlite3.Connection, name: str, path: Path) -> None:
    """A CSV file as a table. A column with only numbers is stored as numbers. Everything else stays text."""
    try: raw = path.read_bytes()
    except OSError: raise NotReady(f"The file {path.name} can't be opened")
    try: t = raw.decode("utf-8-sig")
    except UnicodeDecodeError: t = raw.decode("cp1252", "replace")
    first = t.split("\n", 1)[0]; rows = list(csv.reader(io.StringIO(t, newline=""), delimiter=max(",;\t", key=first.count))); rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows: raise NotReady(f"The file {path.name} is empty")
    heads = [h.strip().lower().replace(" ", "_") for h in rows[0]]
    if len(set(heads)) != len(heads) or not all(heads): raise NotReady(f"The headings in {path.name} are empty or there twice")
    for n, r in enumerate(rows[1:], 2):
        if len(r) != len(heads): raise NotReady(f"{path.name}, line {n}: {len(r)} columns, but {len(heads)} headings")
    def number(v: str) -> bool:
        v = v.strip(); return not v or (v.removeprefix("-").replace(".", "", 1).isdecimal() and v.isascii() and not (len(v) > 1 and v[0] == "0" and v[1] != "."))
    kinds = [all(number(r[i]) for r in rows[1:]) for i in range(len(heads))]; q = lambda s: '"' + s.replace('"', '""') + '"'
    db.execute(f"CREATE TABLE {q(name)} ({', '.join(q(h) for h in heads)})"); value = lambda v, k: None if not v.strip() else (float(v) if "." in v else int(v)) if k else v.strip(); db.executemany(f"INSERT INTO {q(name)} VALUES ({', '.join('?' * len(heads))})", ([value(v, k) for v, k in zip(r, kinds)] for r in rows[1:]))


class Source:
    def __init__(self, r: Report, patience: float = 30):
        if r.database:
            if not r.database.is_file(): raise NotReady(f"The database {r.database.name} was not found")
            self.db = sqlite3.connect(f"{r.database.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
        else:
            self.db = sqlite3.connect(":memory:")
            try: [table(self.db, k, p) for k, p in r.files.items()]
            except NotReady: self.db.close(); raise
            self.db.commit()
        self.db.execute("PRAGMA query_only = ON"); self.end = time.monotonic() + patience; self.db.set_progress_handler(lambda: time.monotonic() > self.end, 10000)
    def ask(self, sql: str, what: str, **v) -> tuple[list[str], list[tuple]]:
        try: c = self.db.execute(sql, {k: x for k, x in v.items() if f":{k}" in sql}); return [d[0] for d in c.description], c.fetchmany(1001)
        except sqlite3.Error as e: raise NotReady(f"{what}: {'it takes too long' if 'interrupted' in str(e) else e}")
    def close(self): self.db.close()


def collect(r: Report, at: datetime, now: datetime) -> dict:
    """All answers for one report. Amounts of money are whole ngwee."""
    a, b, before = period(r.when, at); s = Source(r); days = {"from": a.isoformat(), "to": b.isoformat()}; old = {"from": before.isoformat(), "to": a.isoformat()}
    def one(f, v):
        rows = s.ask(f.sql, f.label, **v)[1]; x = rows[0][0] if rows and rows[0] else None
        if x is not None and f.kind != "text" and not isinstance(x, (int, float)): raise NotReady(f"{f.label}: {str(x)[:40]!r} is not a number")
        return x
    try:
        newest = None
        if r.fresh:
            x = s.ask(r.fresh[0], "fresh", **days)[1]; x = x[0][0] if x and x[0] else None
            if x is None: raise NotReady("There is no data yet")
            try: newest = datetime.fromisoformat(str(x))
            except ValueError: raise NotReady(f"fresh: {str(x)[:40]!r} is not a date")
            newest = newest if newest.tzinfo else newest.replace(tzinfo=now.tzinfo)
            if now - newest > timedelta(hours=r.fresh[1]): raise NotReady(f"The data is old. The newest entry is from {newest.astimezone(now.tzinfo):%d %B %Y, %H:%M}")
        figures = [(f, one(f, days), one(f, old) if f.kind != "text" else None) for f in r.figures]; chart = None
        if r.chart:
            _, rows = s.ask(r.chart.sql, r.chart.title, **days)
            if any(len(x) != 2 or not isinstance(x[1], (int, float, type(None))) for x in rows) or len(rows) > 62: raise NotReady(f"{r.chart.title}: a chart needs two columns, a name and a number, and up to 62 lines")
            chart = [(str(x[0]), x[1] or 0) for x in rows]
        tables = [(t, *s.ask(t.sql, t.title, **days)) for t in r.tables]
    finally: s.close()
    return {"from": a, "to": b, "before": before, "figures": figures, "chart": chart, "tables": tables, "newest": newest, "empty": not any(x for _, x, _ in figures) and not any(v for _, v in chart or []) and not any(rows for _, _, rows in tables)}
