"""An invented shop and six days with typical trouble. The clock is moved by the demo, and nothing is sent."""
import json, random, shutil, sqlite3, sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from app.conf import load
from app.mailer import STATES, Mailer
from app.send import Folder, Temporary

ZONE = ZoneInfo("Africa/Lusaka"); WORTH = "SUM(quantity * price)"; RANGE = "FROM sales WHERE day >= :from AND day < :to"
SETTINGS = {"business": "Mosi Trading", "owner": "owner@mosi.example", "out": "out", "reports": [
    {"name": "Daily sales", "when": {"every": "day", "at": "06:30"}, "to": ["owner@mosi.example", "manager@mosi.example"], "database": "shop.db", "figures": [{"label": "Sales", "sql": f"SELECT {WORTH} {RANGE}", "as": "money"}, {"label": "Receipts", "sql": f"SELECT COUNT(DISTINCT receipt) {RANGE}"}], "chart": {"title": "Sales by hour", "sql": f"SELECT substr(time, 1, 2) || ':00', {WORTH} {RANGE} GROUP BY 1 ORDER BY 1", "as": "money"}, "tables": [{"title": "Best products", "sql": f"SELECT product AS Product, SUM(quantity) AS Sold, {WORTH} AS Sales {RANGE} GROUP BY 1 ORDER BY 3 DESC LIMIT 10", "columns": {"Sold": "number", "Sales": "money"}}, {"title": "Order soon", "sql": "SELECT product AS Product, stock AS Left, low AS Limit_ FROM stock WHERE stock <= low ORDER BY product".replace("Limit_", "'Order at'"), "columns": {"Left": "number", "Order at": "number"}}], "fresh": {"sql": "SELECT MAX(day || 'T' || time) FROM sales", "hours": 24}},
    {"name": "Weekly overview", "when": {"every": "week", "day": "Monday", "at": "07:00"}, "to": ["owner@mosi.example"], "database": "shop.db", "figures": [{"label": "Sales", "sql": f"SELECT {WORTH} {RANGE}", "as": "money"}, {"label": "Receipts", "sql": f"SELECT COUNT(DISTINCT receipt) {RANGE}"}, {"label": "Sales for each receipt", "sql": f"SELECT {WORTH} / COUNT(DISTINCT receipt) {RANGE}", "as": "money"}], "chart": {"title": "Sales by day", "sql": f"SELECT day, {WORTH} {RANGE} GROUP BY 1 ORDER BY 1", "as": "money"}, "tables": [{"title": "Products", "sql": f"SELECT product AS Product, SUM(quantity) AS Sold, {WORTH} AS Sales {RANGE} GROUP BY 1 ORDER BY 3 DESC", "columns": {"Sold": "number", "Sales": "money"}}]},
    {"name": "Returned goods", "when": {"every": "day", "at": "06:45"}, "to": ["manager@mosi.example"], "files": {"returns": "returns.csv"}, "empty": "skip", "tables": [{"title": "Returned yesterday", "sql": "SELECT product AS Product, reason AS Reason FROM returns WHERE day >= :from AND day < :to"}]}]}
GOODS = [("Maize meal 25 kg", 24500, 60), ("Cooking oil 2 L", 9800, 45), ("Sugar 2 kg", 6200, 52), ("Bread", 2400, 110), ("Rice 5 kg", 15500, 30), ("Soap", 1450, 70), ("Candles", 1800, 24), ("Batteries", 3500, 12)]


def sell(db, day, r):
    for n in range(r.randint(50, 75) + (20 if day.weekday() == 5 else 0) - (35 if day.weekday() == 6 else 0)):
        t = f"{min(18, 8 + int(r.triangular(0, 11, 8))):02d}:{r.randint(0, 59):02d}"
        for g in r.sample(GOODS, r.randint(1, 3)): db.execute("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?)", (f"{day:%m%d}-{n + 1}", day.isoformat(), t, g[0], r.randint(1, 3), g[1]))
    db.commit()


def main(top: Path) -> None:
    shutil.rmtree(top, ignore_errors=True); top.mkdir(parents=True); r = random.Random(8); start = datetime(2027, 1, 8, 8, 0, tzinfo=ZONE); db = sqlite3.connect(top / "shop.db"); db.executescript("CREATE TABLE sales (receipt TEXT, day TEXT, time TEXT, product TEXT, quantity INTEGER, price INTEGER); CREATE TABLE stock (product TEXT, stock INTEGER, low INTEGER)"); db.executemany("INSERT INTO stock VALUES (?, ?, ?)", [(g[0], r.randint(3, g[2]), 15) for g in GOODS])
    for d in range(-21, 0): sell(db, (start + timedelta(d)).date(), r)
    (top / "returns.csv").write_text("day,product,reason\n2027-01-09,Batteries,Did not work\n", "utf-8"); (top / "mailer.json").write_text(json.dumps(SETTINGS, indent=2), "utf-8"); clock = [start]; down = [False]; folder = Folder(top / "out" / "outbox")
    def send(m):
        if down[0]: raise Temporary("The mail server can't be reached")
        folder(m)
    m = Mailer(load(top / "mailer.json"), send, lambda: clock[0]); seen = {}
    def round_(t, note):
        clock[0] = t; m.run(); print(f"\n{t:%A %H:%M}  {note}")
        for x in sorted(m.book(200), key=lambda x: x["due"]):
            k = (x["report"], x["due"], x["address"]); v = (x["made"], x["state"], x["why"], x["reason"])
            if seen.get(k) != v: seen[k] = v; print(f"   {x['report'].removeprefix('! ')}{' (word to the owner)' if x['report'][0] == '!' else ''}: " + (f"{x['address']}: {STATES[x['state']]}{f'. {x['why']}' if x['why'] else ''}" if x["address"] else f"not ready. {x['reason']}" if x["made"] == "not ready" else "nothing to report, so nothing is sent"))
    at = lambda d, h, n=0: start.replace(hour=h, minute=n) + timedelta(d)
    round_(start, "The program starts. New reports begin with their next time"); sell(db, start.date(), r); round_(at(1, 7), "A normal morning"); round_(at(1, 7, 1), "One minute later: nothing is sent twice")
    down[0] = True; sell(db, at(1, 7).date(), r); round_(at(2, 7), "The mail server is down"); down[0] = False; round_(at(2, 7, 6), "It is back, and the report goes out")
    sell(db, at(2, 7).date(), r); round_(at(3, 7, 5), "Monday: the weekly report as well"); round_(at(4, 7), "The till did not save yesterday's sales. Only the owner is told"); sell(db, at(3, 7).date(), r); round_(at(4, 9), "The sales are there now, so the report is made")
    for d in (4, 5, 6): sell(db, at(d, 7).date(), r)
    round_(at(7, 12), "The computer was off for two days. One report for yesterday, not three"); print(f"\nReports: {(top / 'out' / 'reports').resolve()}\nMessages: {(top / 'out' / 'outbox').resolve()}"); m.close(); db.close()


if __name__ == "__main__": sys.stdout.reconfigure(encoding="utf-8", errors="replace"); main(Path("demo"))
