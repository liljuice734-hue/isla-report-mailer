"""One page or a few, to read on a phone or on paper."""
from datetime import date, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from .conf import Conf, Report
from .when import title

INK, SOFT, LINE, BLUE = (HexColor(x) for x in ("#1b2733", "#5a6875", "#d5dbe1", "#2a6fb0")); WIDE = A4[0] - 40 * mm; MOST = 40
FONTS = (("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"), ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"))


def fonts() -> tuple[str, str]:
    for a, b in FONTS:
        if Path(a).exists() and Path(b).exists(): pdfmetrics.registerFont(TTFont("Text", a)); pdfmetrics.registerFont(TTFont("Strong", b)); return "Text", "Strong"
    return "Helvetica", "Helvetica-Bold"


def show(v, kind: str, currency: str) -> str:
    if v is None: return "–"
    if isinstance(v, (int, float)) and kind == "money": n = round(v); return f"{'-' if n < 0 else ''}{currency}{abs(n) // 100:,}{f'.{abs(n) % 100:02d}' if n % 100 else ''}"
    if isinstance(v, (int, float)) and kind == "percent": return f"{v:.0f}%"
    if isinstance(v, float): return f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{v:,}" if isinstance(v, int) and kind == "number" else str(v)


def compare(now, before, kind: str, currency: str, name: str) -> str:
    if now is None or before is None or kind == "text": return ""
    d = now - before; word = "More" if d > 0 else "Less"
    if not d: return f"Same as {name}"
    return f"{word} than {name} by {show(abs(d), kind, currency)}"


def before_name(r: Report) -> str: return {"day": "the day before", "week": "the week before", "month": "the month before"}[r.when.every]


def label(t: str) -> str:
    try: d = date.fromisoformat(t[:10]); return f"{d.day} {d:%b}"
    except ValueError: return t


def chart(rows, kind: str, currency: str, font: str) -> Drawing:
    h, left, low = 52 * mm, 19 * mm, 7 * mm; d = Drawing(WIDE, h); top, bottom = max(0, *(v for _, v in rows)), min(0, *(v for _, v in rows)); size = 1
    while not any(k * size * 4 >= max(top, -bottom, 1) for k in (1, 2, 5)): size *= 10
    step = next(k * size for k in (1, 2, 5) if k * size * 4 >= max(top, -bottom, 1)); hi, lo = step * -(-top // step), step * (bottom // step); hi = hi if hi > lo else lo + step; y = lambda v: low + (v - lo) / (hi - lo) * (h - low - 5 * mm); v = lo
    while v <= hi: d.add(Line(left, y(v), WIDE, y(v), strokeColor=INK if v == 0 else LINE, strokeWidth=.7 if v == 0 else .5)); d.add(String(left - 5, y(v) - 3, show(v, kind, currency), fontName=font, fontSize=8, fillColor=SOFT, textAnchor="end")); v += step
    slot = (WIDE - left) / len(rows); wide = min(slot * .72, 13 * mm); every = 1
    while every < len(rows) and max(pdfmetrics.stringWidth(label(t), font, 8) for t, _ in rows) + 5 > slot * every: every += 1
    for i, (t, n) in enumerate(rows):
        x = left + (i + .5) * slot
        if n: d.add(Rect(x - wide / 2, min(y(0), y(n)), wide, abs(y(n) - y(0)), fillColor=BLUE, strokeColor=None))
        if i % every == 0: d.add(String(x, 0, label(t), fontName=font, fontSize=8, fillColor=SOFT, textAnchor="middle"))
    return d


def write(c: Conf, r: Report, x: dict, path: Path, made: datetime) -> None:
    font, bold = fonts(); style = lambda n, **k: ParagraphStyle(n, fontName=k.pop("fontName", font), textColor=k.pop("textColor", INK), **k); p = lambda t, s: Paragraph(escape(str(t)), s)
    text, h1, h2 = style("t", fontSize=10.5, leading=15), style("h1", fontName=bold, fontSize=22, leading=27, spaceAfter=2), style("h2", fontName=bold, fontSize=13, leading=17, spaceBefore=16, spaceAfter=6, keepWithNext=1); soft = style("s", textColor=SOFT, fontSize=9.5, leading=12.5); big = style("b", fontName=bold, fontSize=18, leading=23); flat = [("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    story = [p(f"{c.business}, {r.name}", soft), p(title(r.when, x["from"], x["to"]), h1), Spacer(1, 10)]
    if x["empty"]: story.append(p("There is nothing to report for this time.", text))
    if f := x["figures"]: t = Table([[p(a.label, soft) for a, _, _ in f], [p(show(v, a.kind, c.currency), big) for a, v, _ in f], [p(compare(v, o, a.kind, c.currency, before_name(r)), soft) for a, v, o in f]], [WIDE / len(f)] * len(f)); t.setStyle(TableStyle(flat)); story.append(t)
    if x["chart"]: story.append(KeepTogether([p(r.chart.title, h2), chart(x["chart"], r.chart.kind, c.currency, font)]))
    for part, heads, rows in x["tables"]:
        story.append(p(part.title, h2))
        if not rows: story.append(p("None.", text)); continue
        kinds = [part.kinds.get(h, "text") for h in heads]; num = [k != "text" for k in kinds]; cell = lambda v, n: p(v, style("r" if n else "c", fontSize=9.5, leading=12.5, alignment=2 if n else 0)); head = lambda v, n: p(v, style("th", fontName=bold, fontSize=9, leading=12, textColor=SOFT, alignment=2 if n else 0))
        want = [max(pdfmetrics.stringWidth(show(v, k, c.currency), font, 9.5) for v in [h, *(z[i] for z in rows[:MOST])]) + 14 for i, (h, k) in enumerate(zip(heads, kinds))]; fixed = sum(w for w, n in zip(want, num) if n); free = [w for w, n in zip(want, num) if not n]; widths = [w if n and fixed < WIDE * .8 else (w / sum(free) * (WIDE - fixed) if free and fixed < WIDE * .8 else WIDE / len(heads)) for w, n in zip(want, num)]
        t = Table([[head(h, n) for h, n in zip(heads, num)], *[[cell(show(v, k, c.currency), n) for v, k, n in zip(z, kinds, num)] for z in rows[:MOST]]], widths, repeatRows=1); t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1, INK), ("LINEBELOW", (0, 1), (-1, -1), .4, LINE), ("LEFTPADDING", (0, 0), (0, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5), ("VALIGN", (0, 0), (-1, -1), "TOP")])); story.append(t)
        if len(rows) > MOST: story.append(p(f"The first {MOST} of {'more than 1,000' if len(rows) > 1000 else len(rows)}.", soft))
    def foot(cv, d): cv.saveState(); cv.setFont(font, 8.5); cv.setFillColor(SOFT); cv.drawString(20 * mm, 11 * mm, f"Made on {made.day} {made:%B %Y, %H:%M}" + (f". Newest entry: {x['newest'].day} {x['newest']:%B, %H:%M}" if x["newest"] else "")); cv.drawRightString(A4[0] - 20 * mm, 11 * mm, f"Page {d.page}"); cv.restoreState()
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=20 * mm - 6, rightMargin=20 * mm - 6, topMargin=18 * mm, bottomMargin=20 * mm, title=f"{r.name}, {title(r.when, x['from'], x['to'])}", author=c.business).build(story, onFirstPage=foot, onLaterPages=foot)


def words(c: Conf, r: Report, x: dict) -> str:
    """The same main figures as text, for people who do not open the PDF."""
    lines = [f"{r.name}, {title(r.when, x['from'], x['to'])}", ""]
    if x["empty"]: lines.append("There is nothing to report for this time.")
    for f, v, old in x["figures"]: t = compare(v, old, f.kind, c.currency, before_name(r)); lines.append(f"{f.label}: {show(v, f.kind, c.currency)}{f'. {t}' if t else ''}")
    return "\n".join([*lines, "", "The full report is in the PDF.", "", c.business, "This message was made by a program. To stop it, please tell us."])
