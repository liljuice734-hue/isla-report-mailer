# Isla Report Mailer

Makes a PDF report from a database or a CSV file, and sends it by email at a set time: each day, week or month.

This is a demo project by IslaTech. The shop, the sales and the addresses are invented, and the demo sends nothing.

## What it does

- Main figures, compared with the day, week or month before, one chart, and tables
- Each person gets each report **once**. This stays true after a restart, or when two copies run at the same time
- **Old data goes to nobody.** If the till did not save yesterday's sales, only the owner gets a message. The report follows when the sales are there
- If the mail server is down, it tries again later, for up to 24 hours
- If the connection breaks while sending, it does not guess. It says "unclear", and a person decides
- After some days without power it sends the last report, not all of them

## Try it

Needs Python 3.12.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python demo.py
```

The demo plays one week in a few seconds: a broken mail server, missing sales and two days without power. The PDFs and the messages are in `demo\out`.

## Use it

Copy `demo\mailer.json` and change it. A report has a time, people, a database or files, and questions in SQL. `:from` is the first day, and `:to` is the day after the last one.

```powershell
.venv\Scripts\python -m app.main preview "Daily sales"   # makes the PDF, sends nothing
.venv\Scripts\python -m app.main run                     # one round
.venv\Scripts\python -m app.main list                    # what was made and sent
```

Let Windows do a round every five minutes:

```powershell
schtasks /Create /SC MINUTE /MO 5 /TN "Isla Report Mailer" /TR "'C:\path\.venv\Scripts\pythonw.exe' -m app.main --settings C:\path\mailer.json run"
```

Set the folder of this project as "Start in" for that task. Or keep a window open with `stay` in place of `run`.

### Sending for real

It starts in test mode: each message becomes a file in `out\outbox`. To send, add this to the settings, and put the password in `MAILER_PASSWORD`:

```json
"mode": "send",
"smtp": { "host": "mail.example.com", "port": 587, "user": "reports@example.com", "from": "reports@example.com" }
```

## Good to know

- Amounts of money are in ngwee in the database. Multiply by 100 in the question if yours are in kwacha.
- It reads SQLite databases and CSV files. Other databases need a small addition.
- It opens the database for reading only. A report can't change it.
- "Sent" means that the mail server took the message. It can still land in the spam folder.
- The PDF is not locked. Send it only to people who may see the numbers.
- PDFs and messages stay in the `out` folder. Delete old ones yourself.

## Tests

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
