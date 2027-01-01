"""python -m app.main run | stay | list | preview "Name" | again "Name" address"""
import argparse, os, sys, time
from datetime import datetime
from pathlib import Path
from .conf import Wrong, load
from .data import NotReady
from .mailer import STATES, Mailer
from .send import Smtp
from .when import due


def main(args: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(prog="python -m app.main", description="Makes reports and sends them on time."); a.add_argument("--settings", type=Path, default=Path("mailer.json")); s = a.add_subparsers(dest="do", required=True)
    s.add_parser("run", help="one round: make what is due, send what waits"); s.add_parser("stay", help="keep running, one round each minute"); s.add_parser("list", help="what was made and sent"); p = s.add_parser("preview", help="make a PDF now and send nothing"); p.add_argument("name"); g = s.add_parser("again", help="send the last one once more"); g.add_argument("name"); g.add_argument("address"); o = a.parse_args(args); m = None
    try:
        c = load(o.settings); send = None
        if c.send:
            if c.smtp["user"] and not os.environ.get("MAILER_PASSWORD"): raise Wrong("Set MAILER_PASSWORD, the password of the mail account")
            send = Smtp(c.smtp["host"], c.smtp["port"], c.smtp["user"], os.environ.get("MAILER_PASSWORD", ""), c.smtp["security"])
        m = Mailer(c, send)
        if o.do == "preview": r = m.one(o.name); _, f = m.make(r, due(r.when, m.now()), "preview"); print(f.resolve()); return 0
        if o.do == "again": m.again(o.name, o.address); print("It goes out with the next round."); return 0
        if o.do == "list":
            for x in m.book(): print(f"{datetime.fromisoformat(x['due']):%d %b %Y %H:%M}  {x['report'].removeprefix('! ')}{' (word to the owner)' if x['report'].startswith('! ') else ''}\n    " + (f"{x['address']}: {STATES[x['state']]}{f'. {x['why']}' if x['why'] else ''}" if x["address"] else f"Not ready: {x['reason']}" if x["made"] == "not ready" else "Nothing to report, so nothing was sent"))
            return 0
        if not c.send: print(f"Test mode: nothing is sent. Messages are kept in {(c.out / 'outbox').resolve()}")
        if o.do == "run": well = m.run(); print("All is well." if well else "Something needs a look: python -m app.main list"); return 0 if well else 1
        while True:
            try: m.run()
            except Wrong as e: print(e, file=sys.stderr)
            time.sleep(60)
    except (Wrong, NotReady) as e: print(e, file=sys.stderr); return 2
    except KeyboardInterrupt: return 0
    finally:
        if m: m.close()


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
