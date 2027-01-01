"""Keeps a book of every report and every address, so nothing is sent twice and nothing is forgotten."""
import re, sqlite3
from datetime import datetime, timedelta
from email.message import EmailMessage
from hashlib import sha256
from . import pdf
from .conf import Conf, Report, Wrong
from .data import NotReady, collect
from .send import Folder, Refused, Temporary, Unclear
from .when import due, title

STATES = {"waiting": "Waits", "sending": "Is being sent", "sent": "Sent", "test": "Test, not sent", "refused": "Refused", "unclear": "Unclear, look at it", "gave up": "Gave up"}


class Mailer:
    def __init__(self, c: Conf, send=None, now=lambda: datetime.now().astimezone()):
        self.c, self.send, self.now = c, send or Folder(c.out / "outbox"), lambda: now().astimezone(c.zone); c.out.mkdir(parents=True, exist_ok=True); self.db = sqlite3.connect(c.out / "book.db", isolation_level=None); self.db.row_factory = sqlite3.Row
        self.db.executescript("""PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS known (report TEXT PRIMARY KEY, since TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS made (report TEXT, due TEXT, state TEXT NOT NULL, why TEXT NOT NULL DEFAULT '', told INTEGER NOT NULL DEFAULT 0, file TEXT NOT NULL DEFAULT '', subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', PRIMARY KEY (report, due));
            CREATE TABLE IF NOT EXISTS mail (report TEXT, due TEXT, address TEXT, state TEXT NOT NULL DEFAULT 'waiting', why TEXT NOT NULL DEFAULT '', tries INTEGER NOT NULL DEFAULT 0, next TEXT NOT NULL, since TEXT NOT NULL, done TEXT, PRIMARY KEY (report, due, address));""")
    def close(self): self.db.close()
    def one(self, name: str) -> Report:
        for r in self.c.reports:
            if r.name.lower() == name.lower(): return r
        raise Wrong(f'There is no report "{name}". There are: {", ".join(r.name for r in self.c.reports)}')
    def file(self, r: Report, at: datetime, folder: str = "reports"):
        d = self.c.out / folder; d.mkdir(parents=True, exist_ok=True); return d / f"{re.sub(r'[^a-z0-9]+', '-', r.name.lower()).strip('-') or 'report'}-{sha256(r.name.encode()).hexdigest()[:4]}-{at:%Y-%m-%d}.pdf"
    def make(self, r: Report, at: datetime, folder: str = "reports"):
        x = collect(r, at, self.now()); f = self.file(r, at, folder); draft = f.with_suffix(".new"); pdf.write(self.c, r, x, draft, self.now())
        try: draft.replace(f)
        except PermissionError: draft.unlink(missing_ok=True); raise NotReady(f"{f.name} is open in another program")
        return x, f

    def run(self) -> bool:
        """One round: make what is due, then send what waits. True if all is well. Only one round runs at a time."""
        lock = sqlite3.connect(self.c.out / "lock.db", timeout=0, isolation_level=None)
        try:
            try: lock.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError: raise Wrong("It is running already")
            # A round before this one stopped in the middle of sending. Nobody knows if the message left.
            self.db.execute("UPDATE mail SET state = 'unclear', why = 'The program stopped while sending' WHERE state = 'sending'")
            for r in self.c.reports: self.due(r)
            self.post(); return self.well()
        finally: lock.close()
    def due(self, r: Report) -> None:
        now = self.now(); known = self.db.execute("SELECT since FROM known WHERE report = ?", (r.name,)).fetchone()
        if not known: self.db.execute("INSERT INTO known VALUES (?, ?)", (r.name, now.isoformat())); return  # a new report begins with its next time, not with the last one
        at = due(r.when, now); key = (r.name, at.isoformat())
        if at <= datetime.fromisoformat(known["since"]): return
        old = self.db.execute("SELECT * FROM made WHERE report = ? AND due = ?", key).fetchone()
        if old and old["state"] != "not ready": return
        try: x, f = self.make(r, at)
        except NotReady as e:
            self.db.execute("INSERT INTO made (report, due, state, why) VALUES (?, ?, 'not ready', ?) ON CONFLICT DO UPDATE SET why = excluded.why", (*key, str(e)))
            if not (old and old["told"]): self.tell(key, f"Not ready: {r.name}", f'The report "{r.name}" for {now.date() if r.when.every == "day" else at.date()} could not be made.\n\n{e}.\n\nIt is tried again at each round until the next report is due. Nobody else was told.\n\n{self.c.business}')
            return
        name = title(r.when, x["from"], x["to"]); self.db.execute("BEGIN")
        try:
            skip = x["empty"] and r.empty == "skip"; self.db.execute("INSERT INTO made (report, due, state, file, subject, body) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET state = excluded.state, why = '', file = excluded.file, subject = excluded.subject, body = excluded.body", (*key, "skipped" if skip else "made", str(f), f"{r.name}: {name}", pdf.words(self.c, r, x)))
            if not skip: self.db.executemany("INSERT INTO mail (report, due, address, next, since) VALUES (?, ?, ?, ?, ?)", [(*key, a, now.isoformat(), now.isoformat()) for a in r.to])
            self.db.execute("COMMIT")
        except BaseException: self.db.execute("ROLLBACK"); raise
    def tell(self, key, subject: str, body: str) -> None:
        """A word to the owner. It goes the same way as a report, but without a PDF."""
        now = self.now().isoformat(); k = (f"! {key[0]}", key[1]); self.db.execute("INSERT OR IGNORE INTO made (report, due, state, subject, body) VALUES (?, ?, 'made', ?, ?)", (*k, subject, body)); self.db.execute("INSERT OR IGNORE INTO mail (report, due, address, next, since) VALUES (?, ?, ?, ?, ?)", (*k, self.c.owner, now, now)); self.db.execute("UPDATE made SET told = 1 WHERE report = ? AND due = ?", key)
    def letter(self, m) -> EmailMessage:
        e = EmailMessage(); sender = self.c.smtp.get("from", "reports@test.example"); e["From"], e["To"], e["Subject"] = f'"{self.c.business.replace(chr(34), "")}" <{sender}>', m["address"], m["subject"]; e["Date"] = self.now(); e["Message-ID"] = f"<{sha256(f'{m['report']}|{m['due']}|{m['address']}'.encode()).hexdigest()[:24]}@{sender.split('@')[1]}>"; e["Auto-Submitted"] = "auto-generated"; e.set_content(m["body"])
        if m["file"]:
            from pathlib import Path
            f = Path(m["file"]); e.add_attachment(f.read_bytes(), maintype="application", subtype="pdf", filename=f.name)
        return e
    def post(self) -> None:
        now = self.now()
        for m in self.db.execute("SELECT mail.*, made.subject, made.body, made.file FROM mail JOIN made USING (report, due) WHERE mail.state = 'waiting'").fetchall():
            if datetime.fromisoformat(m["next"]) > now: continue
            key = (m["report"], m["due"], m["address"]); put = lambda state, why="", **k: self.db.execute(f"UPDATE mail SET state = ?, why = ?, done = ?{''.join(f', {n} = ?' for n in k)} WHERE report = ? AND due = ? AND address = ?", (state, why, None if state in ("waiting", "sending") else self.now().isoformat(), *k.values(), *key))
            try: e = self.letter(m)
            except OSError: put("refused", "The PDF is no longer there"); continue
            put("sending", tries=m["tries"] + 1)
            try: self.send(e); put("sent" if self.c.send else "test")
            except Temporary as x:
                if now - datetime.fromisoformat(m["since"]) > timedelta(hours=24): put("gave up", str(x))
                else: put("waiting", str(x), next=(now + timedelta(minutes=min(60, 5 * 2 ** m["tries"]))).isoformat())
            except Refused as x: put("refused", str(x))
            except Unclear as x: put("unclear", str(x))
    def well(self) -> bool:
        """Looks at the last time of each report only, so an old fault does not ring for ever."""
        for r in self.c.reports:
            last = self.db.execute("SELECT * FROM made WHERE report = ? ORDER BY due DESC LIMIT 1", (r.name,)).fetchone()
            if last and (last["state"] == "not ready" or self.db.execute("SELECT 1 FROM mail WHERE report = ? AND due = ? AND (state IN ('refused', 'unclear', 'gave up') OR (state = 'waiting' AND tries > 0))", (r.name, last["due"])).fetchone()): return False
        return True
    def again(self, name: str, address: str) -> None:
        """A person decides to send the last one once more."""
        r = self.one(name); m = self.db.execute("SELECT * FROM mail WHERE report = ? AND address = ? ORDER BY due DESC LIMIT 1", (r.name, address)).fetchone()
        if not m: raise Wrong(f"Nothing was made for {address} yet")
        if m["state"] in ("waiting", "sending"): raise Wrong("It is waiting already")
        now = self.now().isoformat(); self.db.execute("UPDATE mail SET state = 'waiting', why = '', next = ?, since = ?, done = NULL WHERE report = ? AND due = ? AND address = ?", (now, now, m["report"], m["due"], m["address"]))
    def book(self, most: int = 30) -> list[dict]: return [dict(x) for x in self.db.execute("SELECT made.report, made.due, made.state AS made, made.why AS reason, mail.address, mail.state, mail.why, mail.tries FROM made LEFT JOIN mail USING (report, due) ORDER BY made.due DESC, made.report, mail.address LIMIT ?", (most,))]
