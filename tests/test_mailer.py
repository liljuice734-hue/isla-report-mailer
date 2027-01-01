import json, socket, sqlite3, threading
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
from zoneinfo import ZoneInfo
import pytest
import demo
from app.conf import Wrong, load
from app.data import NotReady, collect
from app.mailer import Mailer
from app.main import main
from app.pdf import compare, show
from app.send import Folder, Refused, Smtp, Temporary, Unclear

Z = ZoneInfo("Africa/Lusaka"); START = datetime(2027, 1, 4, 8, tzinfo=Z)
BASE = {"business": "Test Shop", "owner": "owner@a.example", "reports": [{"name": "Daily", "when": {"every": "day", "at": "07:00"}, "to": ["a@a.example", "b@a.example"], "database": "s.db", "figures": [{"label": "Sales", "sql": "SELECT SUM(amount) FROM sales WHERE day >= :from AND day < :to", "as": "money"}]}]}


class World:
    def __init__(self, top, **report):
        self.top, self.t, self.sent, self.fail = top, START, [], {}; self.conf = json.loads(json.dumps(BASE)); self.conf["reports"][0].update(report); self.conf["reports"][0] = {k: v for k, v in self.conf["reports"][0].items() if v is not None}
        self.db = sqlite3.connect(top / "s.db"); self.db.execute("CREATE TABLE sales (day TEXT, amount INTEGER)"); self.open()
    def open(self): (self.top / "mailer.json").write_text(json.dumps(self.conf), "utf-8"); self.m = Mailer(load(self.top / "mailer.json"), self.send, lambda: self.t)
    def send(self, e):
        if x := self.fail.get(e["To"]): raise x
        self.sent.append(e)
    def sell(self, day, amount): self.db.execute("INSERT INTO sales VALUES (?, ?)", (day, amount)); self.db.commit()
    def go(self, **later): self.t += timedelta(**later); return self.m.run()
    def states(self): return {(x["report"], x["address"]): x["state"] for x in self.m.book()}


@pytest.fixture
def w(tmp_path): x = World(tmp_path); yield x; x.m.close(); x.db.close()


def test_once_for_each_person_with_the_pdf(w):
    assert w.go() and not w.sent, "a new report waits for its next time"; w.sell("2027-01-04", 123450); w.sell("2027-01-05", 999); w.go(hours=23)
    assert [e["To"] for e in w.sent] == ["a@a.example", "b@a.example"]; e = w.sent[0]; assert e["Subject"] == "Daily: Monday 4 January 2027" and "Sales: K1,234.50" in e.get_body().get_content(); pdf = next(e.iter_attachments()); assert pdf.get_content().startswith(b"%PDF") and pdf.get_filename().endswith("2027-01-05.pdf")
    w.go(minutes=1); w.m.close(); w.open(); w.go(minutes=1); assert len(w.sent) == 2, "also after a new start"


def test_after_a_week_off_only_the_last_one(w): w.go(); w.sell("2027-01-12", 100); w.go(days=9); assert len(w.sent) == 2 and "12 January" in w.sent[0]["Subject"]


def test_temporary_trouble_waits_longer_each_time_and_ends(w):
    w.go(); w.fail["a@a.example"] = Temporary("down"); assert w.go(days=1) is False; assert len(w.sent) == 1; w.go(minutes=4); tries = lambda: next(x["tries"] for x in w.m.book() if x["address"] == "a@a.example"); assert tries() == 1; w.go(minutes=1); assert tries() == 2; w.go(minutes=5); assert tries() == 2
    w.fail.clear(); w.go(minutes=5); assert len(w.sent) == 2 and w.m.well()
    w.fail["a@a.example"] = Temporary("down"); w.go(days=1); [w.go(hours=2) for _ in range(13)]; assert "gave up" in [x["state"] for x in w.m.book()]


def test_unclear_and_refused_are_not_tried_again(w):
    w.go(); w.fail = {"a@a.example": Unclear("?"), "b@a.example": Refused("550")}; assert w.go(days=1) is False; w.fail = {}; w.go(hours=3); assert not w.sent; w.m.again("daily", "a@a.example"); w.go(minutes=1); assert [e["To"] for e in w.sent] == ["a@a.example"]
    with pytest.raises(Wrong): w.m.again("daily", "x@a.example")
    with pytest.raises(Wrong): w.m.again("other", "a@a.example")


def test_a_stop_while_sending_is_unclear(w):
    w.go(); w.fail["a@a.example"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt): w.go(days=1)
    w.fail = {}; w.go(minutes=1); assert w.states() == {("Daily", "a@a.example"): "unclear", ("Daily", "b@a.example"): "sent" if w.m.c.send else "test"}


def test_old_data_goes_to_nobody_but_the_owner(tmp_path):
    w = World(tmp_path, fresh={"sql": "SELECT MAX(day) FROM sales", "hours": 48}); w.go(); assert w.go(days=1) is False; assert [e["To"] for e in w.sent] == ["owner@a.example"] and "no data yet" in w.sent[0].get_content() and not list(w.sent[0].iter_attachments()); w.sell("2027-01-01", 5); w.go(minutes=1); assert len(w.sent) == 1; w.sell("2027-01-04", 5); assert w.go(minutes=1); assert [e["To"] for e in w.sent[1:]] == ["a@a.example", "b@a.example"]; w.m.close(); w.db.close()


def test_nothing_to_report(tmp_path, w):
    w.go(); w.go(days=1); assert "nothing to report" in w.sent[0].get_body().get_content(); w.m.close(); w.conf["reports"][0]["empty"] = "skip"; w.open(); w.go(days=1); assert len(w.sent) == 2


def test_only_one_at_a_time(w):
    w.go(); w.sell("2027-01-04", 1); other = Mailer(w.m.c, w.send, lambda: w.t); said = []
    def send(e):
        try: other.run()
        except Wrong as x: said.append(str(x))
    w.m.send = send; w.go(days=1); assert said == ["It is running already"] * 2; other.close()


def test_a_report_can_not_change_the_database(tmp_path, w):
    w.conf["reports"][0]["figures"][0]["sql"] = "WITH x AS (SELECT 1) DELETE FROM sales"; w.m.close(); w.open(); w.sell("2027-01-04", 1)
    with pytest.raises(NotReady, match="readonly|read-only"): collect(w.m.c.reports[0], w.t, w.t)
    assert w.db.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 1


def test_a_query_that_never_ends(w, monkeypatch):
    from app import data
    w.conf["reports"][0]["figures"][0]["sql"] = "WITH RECURSIVE x(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM x) SELECT COUNT(*) FROM x"; w.m.close(); w.open(); monkeypatch.setattr(data.Source.__init__, "__defaults__", (0.2,))
    with pytest.raises(NotReady, match="too long"): collect(w.m.c.reports[0], w.t, w.t)


@pytest.mark.parametrize("text, why", [("", "empty"), ("a,a\n1,2\n", "twice"), ("day,x\n1\n", "line 2: 1 columns")])
def test_wrong_files(tmp_path, text, why):
    w = World(tmp_path, database=None, files={"r": "r.csv"}); (tmp_path / "r.csv").write_text(text)
    with pytest.raises(NotReady, match=why): collect(w.m.c.reports[0], w.t, w.t)
    w.m.close(); w.db.close()


def test_files_keep_phone_numbers_and_count_numbers(tmp_path):
    w = World(tmp_path, database=None, files={"r": "r.csv"}, figures=None, tables=[{"title": "T", "sql": "SELECT phone, amount * 2 AS a, \"first name\" IS NULL FROM r".replace('\"first name\"', "first_name")}]); (tmp_path / "r.csv").write_bytes("\ufeffphone;amount;First name\n0970000011;1.5;\n0970000012;2;x\n".encode()); assert collect(w.m.c.reports[0], w.t, w.t)["tables"][0][2] == [("0970000011", 3.0, 1), ("0970000012", 4, 0)]; w.m.close(); w.db.close()


@pytest.mark.parametrize("change, why", [({"when": {"every": "day", "at": "7:00"}}, "07:00"), ({"when": {"every": "month", "day": 31, "at": "07:00"}}, "1 to 28"), ({"when": {"every": "week", "day": "Mon", "at": "07:00"}}, "Monday"), ({"to": []}, "1 to 20"), ({"to": ["a"]}, "complete"), ({"to": ["a@b.example\nBcc: x@y.example"]}, "complete"), ({"figures": []}, "nothing to show"), ({"figures": [{"label": "x", "sql": "DROP TABLE sales"}]}, "SELECT"), ({"files": {"a": "b"}}, "one of the two"), ({"colour": "red"}, "unknown setting colour"), ({"empty": "no"}, "skip")])
def test_wrong_settings(tmp_path, change, why):
    d = json.loads(json.dumps(BASE)); d["reports"][0].update(change); (tmp_path / "m.json").write_text(json.dumps(d))
    with pytest.raises(Wrong, match=why): load(tmp_path / "m.json")


def test_words(): assert show(-123456, "money", "K") == "-K1,234.56" and show(1234, "number", "K") == "1,234" and show(2.50, "number", "K") == "2.5" and show(None, "money", "K") == "–" and compare(5, 5, "number", "K", "yesterday") == "Same as yesterday" and compare(300, 500, "money", "K", "the day before") == "Less than the day before by K2"


class Server(threading.Thread):
    """A tiny mail server that answers as the test wants."""
    def __init__(self, **say): super().__init__(daemon=True); self.say, self.got = say, b""; self.s = socket.create_server(("127.0.0.1", 0)); self.port = self.s.getsockname()[1]; self.start()
    def run(self):
        c, _ = self.s.accept(); f = c.makefile("rb"); put = lambda t: c.sendall(t.encode() + b"\r\n"); put("220 hi")
        for line in f:
            word = line[:4].upper().decode().strip()
            if word == "DATA":
                put("354 go")
                for x in f:
                    if x == b".\r\n": break
                    self.got += x
                if self.say.get("END") == "cut": c.shutdown(2); c.close(); return
                put(self.say.get("END", "250 ok"))
            elif word == "QUIT": put("221 bye"); break
            else: put(self.say.get(word, "250 ok"))
        c.close()


@pytest.mark.parametrize("say, error", [({}, None), ({"RCPT": "550 no"}, Refused), ({"RCPT": "450 later"}, Temporary), ({"END": "554 spam"}, Refused), ({"END": "451 later"}, Temporary), ({"END": "cut"}, Unclear), ({"MAIL": "451 later"}, Temporary)])
def test_a_real_connection(say, error):
    s = Server(**say); e = EmailMessage(); e["From"], e["To"], e["Subject"] = "a@a.example", "b@a.example", "Mulishani"; e.set_content("Text"); e.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="r.pdf"); send = Smtp("127.0.0.1", s.port, "", "", "none", 5)
    if error:
        with pytest.raises(error): send(e)
    else: send(e); s.join(5); assert next(message_from_bytes(s.got, policy=policy.default).iter_attachments()).get_content() == b"%PDF"


def test_no_server():
    with pytest.raises(Temporary): Smtp("127.0.0.1", 1, "", "", "none", 2)(EmailMessage())


def test_test_mode_writes_a_file_and_the_commands_work(tmp_path, capsys):
    w = World(tmp_path); w.m.close(); w.m = Mailer(w.m.c, None, lambda: w.t); w.go(); w.go(days=1); f = list((tmp_path / "out" / "outbox").glob("*.eml")); assert len(f) == 2 and message_from_bytes(f[0].read_bytes(), policy=policy.default)["Subject"] == "Daily: Monday 4 January 2027"; w.m.close(); s = ["--settings", str(tmp_path / "mailer.json")]; assert main([*s, "list"]) == 0 and "Test, not sent" in capsys.readouterr().out; assert main([*s, "preview", "daily"]) == 0 and capsys.readouterr().out.strip().endswith(".pdf"); assert main([*s, "preview", "x"]) == 2 and "There are: Daily" in capsys.readouterr().err; assert main(["--settings", "nowhere.json", "run"]) == 2; w.db.close()


def test_real_mode_needs_a_password(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("MAILER_PASSWORD", raising=False); d = {**BASE, "mode": "send", "smtp": {"host": "mail.example", "from": "a@a.example", "user": "a"}}; (tmp_path / "m.json").write_text(json.dumps(d)); assert main(["--settings", str(tmp_path / "m.json"), "run"]) == 2 and "MAILER_PASSWORD" in capsys.readouterr().err


def test_the_demo_says_what_the_readme_says(tmp_path, capsys): demo.main(tmp_path / "demo"); t = capsys.readouterr().out; assert t.count("nothing is sent twice\n\n") == 1 and "(word to the owner)" in t and len(list((tmp_path / "demo" / "out" / "outbox").glob("*.eml"))) == 13
