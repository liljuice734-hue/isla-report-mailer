"""The settings file. Everything is checked at the start, and what is wrong is named."""
import json, re
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"); KINDS = ("money", "number", "text", "percent")


class Wrong(ValueError): pass


@dataclass(frozen=True)
class When: every: str; at: tuple[int, int]; day: int = 0  # week: 0 is Monday. month: 1 to 28


@dataclass(frozen=True)
class Figure: label: str; sql: str; kind: str


@dataclass(frozen=True)
class Part: title: str; sql: str; kind: str = "number"; kinds: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Report: name: str; when: When; to: tuple[str, ...]; database: Path | None; files: dict; figures: tuple[Figure, ...]; chart: Part | None; tables: tuple[Part, ...]; fresh: tuple[str, int] | None; empty: str


@dataclass(frozen=True)
class Conf: business: str; currency: str; zone: ZoneInfo; out: Path; owner: str; send: bool; smtp: dict; reports: tuple[Report, ...]


def keys(d, where: str, need: tuple, may: tuple = ()) -> dict:
    if not isinstance(d, dict): raise Wrong(f"{where}: this must be a group in {{ }}")
    if miss := [k for k in need if k not in d]: raise Wrong(f"{where}: {', '.join(miss)} is missing")
    if more := [k for k in d if k not in need + may]: raise Wrong(f"{where}: unknown setting {', '.join(more)}")
    return d


def text(v, where: str, most: int = 200) -> str:
    if not isinstance(v, str) or not v.strip() or len(v) > most or re.search(r"[\x00-\x1f\x7f]", v): raise Wrong(f"{where}: this must be a short text")
    return v.strip()


def address(v, where: str) -> str:
    if not isinstance(v, str) or len(v) > 254 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,63}", v): raise Wrong(f"{where}: {v!r} is not a complete email address")
    return v


def sql(v, where: str) -> str:
    v = text(v.replace("\n", " ") if isinstance(v, str) else v, where, 5000)
    if not re.match(r"(?i)(select|with)\b", v): raise Wrong(f"{where}: a query must begin with SELECT")
    return v


def kind(v, where: str) -> str:
    if v not in KINDS: raise Wrong(f"{where}: use one of {', '.join(KINDS)}")
    return v


def when(d, where: str) -> When:
    keys(d, where, ("every", "at"), ("day",)); m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", d["at"] if isinstance(d["at"], str) else ""); every, day = d["every"], d.get("day")
    if not m: raise Wrong(f'{where}: write the time like "07:00"')
    if every == "day" and day is None: n = 0
    elif every == "week" and day in DAYS: n = DAYS.index(day)
    elif every == "month" and type(day) is int and 1 <= day <= 28: n = day
    else: raise Wrong(f'{where}: use "day", or "week" with a day such as "Monday", or "month" with a day from 1 to 28')
    return When(every, (int(m[1]), int(m[2])), n)


def load(path: Path) -> Conf:
    try: d = json.loads(path.read_text("utf-8-sig"))
    except FileNotFoundError: raise Wrong(f"There is no file {path}")
    except ValueError as e: raise Wrong(f"{path} can't be read: {e}")
    keys(d, "Settings", ("business", "owner", "reports"), ("currency", "zone", "out", "mode", "smtp")); home = path.resolve().parent; mode = d.get("mode", "test"); reports = []
    if mode not in ("test", "send"): raise Wrong('mode: use "test" or "send"')
    smtp = d.get("smtp", {})
    if mode == "send":
        keys(smtp, "smtp", ("host", "from"), ("port", "user", "security")); address(smtp["from"], "smtp from"); text(smtp["host"], "smtp host"); smtp = {"port": 587, "user": "", "security": "starttls", **smtp}
        if smtp["security"] not in ("starttls", "tls"): raise Wrong('smtp security: use "starttls" or "tls"')
    try: zone = ZoneInfo(d.get("zone", "Africa/Lusaka"))
    except Exception: raise Wrong(f"zone: {d.get('zone')!r} is not known")
    if not isinstance(d["reports"], list) or not d["reports"]: raise Wrong("reports: write at least one")
    for i, r in enumerate(d["reports"], 1):
        w = f"Report {i}"; keys(r, w, ("name", "when", "to"), ("database", "files", "figures", "chart", "tables", "fresh", "empty")); name = text(r["name"], f"{w}, name", 80); w = name
        if name.lower() in (x.name.lower() for x in reports): raise Wrong(f"{w}: this name is there twice")
        if not isinstance(r["to"], list) or not r["to"] or len(r["to"]) > 20: raise Wrong(f"{w}, to: write 1 to 20 addresses")
        if ("database" in r) == ("files" in r): raise Wrong(f'{w}: needs "database" or "files", one of the two')
        files = {k: home / text(v, f"{w}, files") for k, v in keys(r.get("files", {}), f"{w}, files", (), tuple(r.get("files", {}))).items()}
        if any(not re.fullmatch(r"[a-z][a-z0-9_]*", k) for k in files): raise Wrong(f"{w}, files: names may have small letters, numbers and _")
        figures = tuple(Figure(text(f["label"], f"{w}, figures", 40), sql(f["sql"], f"{w}, figures"), kind(f.get("as", "number"), f"{w}, figures")) for f in (keys(f, f"{w}, figures", ("label", "sql"), ("as",)) for f in r.get("figures", [])))
        part = lambda p, n: Part(text(keys(p, f"{w}, {n}", ("title", "sql"), ("as", "columns"))["title"], f"{w}, {n}"), sql(p["sql"], f"{w}, {n}"), kind(p.get("as", "number"), f"{w}, {n}"), {c: kind(k, f"{w}, {n}") for c, k in p.get("columns", {}).items()}); chart = part(r["chart"], "chart") if "chart" in r else None; tables = tuple(part(p, "tables") for p in r.get("tables", []))
        if not (figures or chart or tables): raise Wrong(f"{w}: there is nothing to show. Add figures, a chart or tables")
        if len(figures) > 4: raise Wrong(f"{w}: up to 4 figures fit on the page")
        fresh = None
        if "fresh" in r:
            f = keys(r["fresh"], f"{w}, fresh", ("sql", "hours"))
            if type(f["hours"]) is not int or not 1 <= f["hours"] <= 10000: raise Wrong(f"{w}, fresh: hours must be a whole number")
            fresh = (sql(f["sql"], f"{w}, fresh"), f["hours"])
        if r.get("empty", "send") not in ("send", "skip"): raise Wrong(f'{w}, empty: use "send" or "skip"')
        reports.append(Report(name, when(r["when"], f"{w}, when"), tuple(dict.fromkeys(address(a, f"{w}, to") for a in r["to"])), home / text(r["database"], f"{w}, database") if "database" in r else None, files, figures, chart, tables, fresh, r.get("empty", "send")))
    return Conf(text(d["business"], "business"), d.get("currency", "K"), zone, home / d.get("out", "out"), address(d["owner"], "owner"), mode == "send", smtp, tuple(reports))
