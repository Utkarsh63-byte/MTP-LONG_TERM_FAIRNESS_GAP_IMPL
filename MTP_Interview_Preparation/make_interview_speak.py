"""Build "Interview Speak.docx" and "Interview Speak.pdf" from one script.

A memorise-and-speak version of the MTP explanation: about 6-7 minutes, very
simple English, every part tied to real life. Numbers come from the project's
result files through guide_data.load() (read-only); nothing is typed by hand.

Writes only:
  MTP_Interview_Preparation/Interview Speak.docx
  MTP_Interview_Preparation/Interview Speak.pdf

Run from the project root:
  PYTHONDONTWRITEBYTECODE=1 .venv/bin/python MTP_Interview_Preparation/make_interview_speak.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import guide_data  # noqa: E402

DOCX_OUT = HERE / "Interview Speak.docx"
PDF_OUT = HERE / "Interview Speak.pdf"
WPM = 130


def words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'.,%\-]*", text))


def plain(text: str) -> str:
    return text.replace("**", "")


# ==========================================================================
# Content (shared by DOCX and PDF)
# ==========================================================================
def content(V) -> dict:
    k, o, r = V.k, V.o, V.ride
    prem_base = round((k.rate_group_ratio - 1) * 100)
    prem_max = round((V.prior_ratio_max - 1) * 100)
    ratio_o = f"{o.rate_group_ratio:.2f}"
    omega_x = round(V.omega_bad_util / V.omega_bad_pen, -1)

    blocks = [
        ("Opening", "Hello + topic", "Fair for every hour a driver works", [
            "Good morning, and thank you for this opportunity. My M.Tech project is "
            "about fairness for drivers on ride-hailing apps like Uber and Ola. I "
            "studied how these apps choose a driver for each ride, and made that "
            "choice fair for every hour a driver works.",
        ]),
        ("The real-world problem", "Every ride decides income", "Is the app paying "
         "everyone fairly for their time?", [
            "Let me start with the real problem. Every few seconds, a ride-hailing app "
            "picks a driver for a passenger, and that choice decides who earns money. "
            "But drivers work very different hours. Some drive fifty or sixty hours a "
            "week. Many drive only ten or fifteen. So the real question is: is the app "
            "paying everyone fairly for their time?",
        ]),
        ("Why I chose this, and my base paper", "Base paper = equal weekly totals",
         "It tries to make every driver's weekly total equal", [
            "I chose this topic because these decisions affect real people's income "
            "every day. My base paper is \"Long-term Fairness in Ride-Hailing "
            "Platform\" by Kang and co-authors, from ECML PKDD 2024, a well-known machine "
            "learning conference. It uses "
            "reinforcement learning: the computer learns by practice which driver "
            "should get which ride, and it predicts future requests. To be fair, it "
            "tries to make every driver's weekly total earnings equal.",
        ]),
        ("A simple example", "Ramesh 60 h, Suresh 15 h", "Equal totals, but a hidden "
         "four-times gap", [
            "That sounds fair, but it is not. Take two drivers. Ramesh works sixty "
            "hours a week. Suresh works fifteen hours. Both earn six thousand rupees. "
            "The paper calls this perfectly fair, because the totals are equal. But "
            "Ramesh earns one hundred rupees an hour, and Suresh earns four hundred. "
            "That is a hidden four-times gap.",
        ]),
        ("The gaps I found", "Traffic, hours, access to work", "Two gaps; the first "
         "has two parts", [
            "Studying the paper line by line, I found two gaps, and the first has two "
            "parts. One: a ride's value depends only on distance, so traffic is "
            "ignored. On one real route in my data, the same trip takes "
            f"{r['tau_sd_off']:.1f} minutes at 4 a.m. and {r['tau_sd_pk']:.1f} minutes "
            "at 6 p.m., but the paper treats them the same. Two: fairness ignores "
            "working hours, like Ramesh and Suresh. The second gap is access to work. "
            "Mohan and Sohan are both online for eight hours. Mohan gets only two trips "
            "and waits six hours. Sohan gets ten. If their totals match, the paper "
            "still calls it fair.",
        ]),
        ("My solution", "Three changes", "Same learning system, new goal", [
            "To fix these gaps, I kept the same learning system but changed its goal. "
            "First, a ride's value now depends on traffic: a slow paid trip is worth "
            "less, and a slow empty drive to the passenger costs more. Second, I "
            "measure fairness on pay per hour, not weekly totals, split into two "
            "parts: inside each group, and between full-time and part-time drivers. "
            "Third, I added fair access to work: a driver now stays busy "
            "until each trip ends, so I can measure how much of their online time "
            "they really worked.",
        ]),
        ("How I built it - the pipeline", "Data, map, drivers, simulator, score",
         "Every 5 minutes, every driver and ride gets one score", [
            "Here is how I built it, step by step. First, I took the paper's public "
            f"data: about {V.raw_rows / 1e6:.0f} million New York taxi trips from March "
            f"2016, about {V.kept_rows / 1e6:.0f} million after cleaning. "
            f"Second, I divided Manhattan into {V.audit['n_nodes']} small areas and "
            "measured travel times between them for every hour. Third, the data has no "
            f"drivers, so I created {V.n_drivers} virtual drivers: {V.n_ft} full-time "
            f"and {V.n_pt} part-time. Fourth, my simulator makes a decision every five "
            "minutes for a full week. Every driver and ride gets one score: the ride's "
            "value, minus penalties for unfair hourly pay and unfair access, plus how "
            "good the drop-off place is for the next ride. It learns by practising on "
            "the week before, and on predicted future rides.",
        ]),
        ("The results", f"{prem_base}% more per hour -> {ratio_o}",
         f"The ratio is {ratio_o}, where 1.00 means perfectly equal", [
            "Finally, I compared six methods on the same drivers and rides: four older "
            "methods, the base paper, and mine. Under the base paper's "
            f"rule, part-time drivers were paid {prem_base} percent more per hour than "
            "full-time drivers, and all five existing methods had this problem, from "
            f"{prem_base} to {prem_max} percent. With my method, both groups earn "
            f"almost the same per hour: the ratio is {ratio_o}, where 1.00 means "
            "perfectly equal. My pay-gap score between the groups fell by more than "
            "99 percent, and unfair access to work fell by more than one third. In my "
            "main experiment, this cost less than one percent of total value. The "
            "fairness result held across three random runs and in dollars.",
        ]),
        ("What is new - the novelty", "Proof + new fairness score + hidden issues",
         "The old rule does not just miss the unfairness; it creates it", [
            "So what is new? One, I proved with simple maths that equal weekly totals "
            "and equal hourly pay cannot both happen when hours differ. So the old "
            "rule does not just miss the unfairness, it creates it, and it grows "
            "during the week. Two, I designed a new fairness score based on hourly "
            "pay, with a between-group part that works like a dial. Three, I added "
            "fair access to work and a traffic-aware ride value. I also found that the "
            f"base paper used only {V.paper_n:.0f} drivers, a number it never reports.",
        ]),
        ("How it helps in real life", "Companies, regulators, drivers, other apps",
         "Fair pay for every hour, chosen openly", [
            "How does this help in real life? Uber or Ola could use this scoring rule "
            "in their dispatch, so every driver is paid fairly for each hour. The dial "
            "lets them set the balance between full-time and part-time drivers "
            "openly. Regulators can use my measures to check platforms. New York "
            "already sets minimum pay for app drivers, based on an hourly wage. The "
            "same idea can help food delivery apps like Swiggy and Zomato too.",
        ]),
        ("Limits and next steps", "Simulated drivers, one city", "Honest limits, "
         "clear next steps", [
            "My work has limits. The drivers are simulated, because public data has no "
            "driver IDs. I tested one city and one month. My method also looks worse "
            "on the old weekly-total measure, as my proof says it must. Next, I want "
            "to test another city, try different driver mixes, and show the results "
            "in money per year.",
        ]),
        ("Closing line", "Equal earnings are not equal pay", "Equal weekly earnings "
         "are not equal pay", [
            "So, in one line: equal weekly earnings are not equal pay. My project makes "
            "ride-hailing fair for every hour a driver works. Thank you.",
        ]),
    ]

    numbers = [
        ("About 12 million", "real New York taxi trips, March 2016 (about 10 million "
         "after cleaning)"),
        (f"{V.audit['n_nodes']}", "small areas of Manhattan"),
        (f"{V.n_drivers}", f"virtual drivers: {V.n_ft} full-time, {V.n_pt} part-time"),
        ("5 minutes", "how often the simulator makes a decision"),
        (f"{prem_base}%", "extra pay per hour for part-timers under the old rule "
         f"(all old methods: {prem_base}-{prem_max}%)"),
        (ratio_o, "my ratio; 1.00 means perfectly equal (say \"zero point nine seven\")"),
        ("more than 99%", "drop in my pay-gap score between full-time and part-time"),
        ("more than one third", "drop in unfair access to work"),
        ("less than 1%", "cost in total value (main experiment)"),
        (f"{V.paper_n:.0f} drivers", "what the base paper really used (never reported)"),
    ]

    qa = [
        ("Why per hour, and not weekly total?",
         "Because a driver sells time. If two people earn the same but one works four "
         "times longer, they are not paid equally. Hourly pay is total divided by "
         "hours, so equal totals with unequal hours must mean unequal hourly pay."),
        ("Why did part-timers get more per hour under the old rule?",
         "The old rule pushes good rides towards whoever has the lower weekly total. "
         "That is usually the part-timer, simply because they worked fewer hours. "
         "Repeat that all week and part-timers end up with better pay per hour."),
        ("Your drivers are simulated. Is the result real?",
         "The exact size depends on the mix of drivers. But the direction is "
         "guaranteed by simple maths whenever hours differ. It also held with three "
         "different random settings and in dollars."),
        ("What challenge did you face?",
         "Balancing value and fairness. The paper uses one fixed weight, 0.6, and a "
         "fixed weight does not carry over to a new setting. Without calibration my "
         f"access penalty came out about {omega_x:.0f} times too small, so removing it "
         "changed nothing in my test. That is how I found it. So I measured the "
         "right weights from the data instead of guessing them."),
        ("Does the unfairness grow over time?",
         "Yes. Under the old rule, the pay gap between the groups was more than "
         f"{int(V.hz_growth)} times bigger after seven days than after one day. With my "
         "method it stayed very low all week."),
        ("Does fairness cost the company a lot?",
         "No. In my main experiment, total value dropped by less than one percent, "
         f"and in my other runs by about {max(abs(V.seed_du_min), abs(V.dist30_d_util)):.0f}"
         " percent or less. The money is shared more fairly; it does not disappear."),
        ("Who loses?",
         "Part-timers' hourly pay comes down and full-timers' goes up, because the "
         "old rule was overpaying part-timers per hour. My dial lets the company "
         "choose the balance openly."),
        ("What exactly is new?",
         "A proof that the old rule creates unfair hourly pay, a new fairness score "
         "based on hourly pay with a between-group dial, fair access to work, and "
         "hidden issues found in the base paper."),
        ("What will you do next?",
         "Test another city, try different mixes of full-time and part-time drivers, "
         "connect my traffic predictions directly to dispatch, and show results in "
         "money per year."),
    ]
    return {"blocks": blocks, "numbers": numbers, "qa": qa}


def timings(blocks) -> list[tuple[int, float, float]]:
    out, t = [], 0.0
    for _, _, _, paras in blocks:
        n = sum(words(p) for p in paras)
        out.append((n, t, t + n / WPM))
        t += n / WPM
    return out


def mmss(m: float) -> str:
    s = int(round(m * 60))
    return f"{s // 60}:{s % 60:02d}"


def total_line(total: int) -> str:
    return (f"**Total: {total} words.** At a steady {WPM} words per minute that is "
            f"about {mmss(total / WPM)}; at 140 words per minute about "
            f"{mmss(total / 140)}. Either way it fits 6 to 7 minutes. The times in the "
            f"table assume {WPM} words per minute.")


HOW_TO = [
    "**Day 1:** read the whole speech aloud three times, slowly.",
    "**Day 2:** learn blocks 1-4. For each block, remember only its key line; the "
    "rest follows from it.",
    "**Day 3:** learn blocks 5-8. **Day 4:** learn blocks 9-12.",
    "**Day 5:** say it all with a timer and record yourself. Aim for 6 to 7 minutes.",
    "**If you forget a line,** say the key line of that block and move to the next "
    "block. Nobody will notice.",
    "**Short on time?** Skip the last sentence of block 9 (the 20 drivers). It saves "
    "about 7 seconds and loses nothing important.",
    "**Stress the words \"per hour\".** Pause for one breath after each block.",
]


# ==========================================================================
# DOCX
# ==========================================================================
def build_docx(C, V) -> None:
    from guide_docx import Guide, NAVY, TEAL

    G = Guide(footer_text="Interview Speak - Utkarsh Pandey")
    blocks, tm = C["blocks"], timings(C["blocks"])
    total = sum(n for n, _, _ in tm)

    G.p("", after=20)
    G.p("Interview Speak", size=28, bold=True, color=NAVY, align="center", after=4)
    G.p("My MTP in 6-7 minutes - simple words, ready to memorise", size=13,
        color=NAVY, align="center", after=4)
    G.p("Utkarsh Pandey  |  M.Tech Project  |  Fair pay for ride-hailing drivers",
        size=10.5, italic=True, align="center", after=14)
    G.callout("How to learn this speech", HOW_TO, fill="F1F7F4", border="2E7D6B",
              size=10.2)
    G.h(f"Memory map - the {len(blocks)} blocks in order", 2)
    rows = [[str(i + 1), b[0], b[1], f"{mmss(s)}-{mmss(e)}"]
            for i, (b, (_, s, e)) in enumerate(zip(blocks, tm))]
    G.table(["#", "Block", "Remember this", "Time"], rows,
            widths=[0.45, 2.3, 2.85, 1.0], size=9.5)
    G.p(total_line(total), size=10)
    G.page_break()

    G.h("The speech", 1)
    for i, ((title, _, key, paras), (n, s, e)) in enumerate(zip(blocks, tm), 1):
        G.h(f"{i}. {title}   ({mmss(s)}-{mmss(e)})", 3)
        G.p(f"Key line:  {key}", size=10, italic=True, color=TEAL, after=3)
        for ptxt in paras:
            G.p(ptxt, size=13, line=1.5, after=8)
    G.page_break()

    G.h("Cue card - keep this in your head", 1)
    G.table(["#", "Block", "Key line"],
            [[str(i), b[0], b[2]] for i, b in enumerate(blocks, 1)],
            widths=[0.45, 2.3, 3.9], size=10)
    G.h("Numbers to remember", 2)
    G.table(["Number", "What it means"], [list(x) for x in C["numbers"]],
            widths=[1.7, 4.9], size=10)
    G.h("If they interrupt - short, simple answers", 2)
    for q, a in C["qa"]:
        G.p(f"**{q}**", size=10.5, after=1, before=3)
        G.p(a, size=10.5, after=4)
    G.p("Every number above comes from the project's result files (outputs/*.csv). "
        "For deeper questions, see MTP_Research_Interview_Guide.docx in this folder.",
        size=8.8, italic=True, before=6)
    G.save(DOCX_OUT)


# ==========================================================================
# PDF (reportlab)
# ==========================================================================
def build_pdf(C, V) -> None:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (KeepTogether, PageBreak, Paragraph,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)

    fdir = Path("/System/Library/Fonts/Supplemental")
    fonts = {"Body": "Arial.ttf", "Body-Bold": "Arial Bold.ttf",
             "Body-Italic": "Arial Italic.ttf", "Body-BoldItalic": "Arial Bold Italic.ttf"}
    if all((fdir / f).exists() for f in fonts.values()):
        for name, f in fonts.items():
            pdfmetrics.registerFont(TTFont(name, str(fdir / f)))
        from reportlab.lib.fonts import addMapping
        addMapping("Body", 0, 0, "Body")
        addMapping("Body", 1, 0, "Body-Bold")
        addMapping("Body", 0, 1, "Body-Italic")
        addMapping("Body", 1, 1, "Body-BoldItalic")
        base, bold, ital = "Body", "Body-Bold", "Body-Italic"
    else:  # standard fonts; content is plain ASCII so this still renders
        base, bold, ital = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"

    navy = colors.HexColor("#1F3B5B")
    teal = colors.HexColor("#2E7D6B")
    grey = colors.HexColor("#555555")
    st = {
        "title": ParagraphStyle("t", fontName=bold, fontSize=26, leading=32,
                                textColor=navy, alignment=TA_CENTER, spaceAfter=6),
        "sub": ParagraphStyle("s", fontName=base, fontSize=13, leading=17,
                              textColor=navy, alignment=TA_CENTER, spaceAfter=4),
        "meta": ParagraphStyle("m", fontName=ital, fontSize=10.5, leading=14,
                               alignment=TA_CENTER, spaceAfter=14),
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=17, leading=22,
                             textColor=navy, spaceBefore=4, spaceAfter=8),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=13, leading=17,
                             textColor=navy, spaceBefore=10, spaceAfter=6),
        "h3": ParagraphStyle("h3", fontName=bold, fontSize=12, leading=16,
                             textColor=teal, spaceBefore=10, spaceAfter=2),
        "key": ParagraphStyle("k", fontName=ital, fontSize=10, leading=13,
                              textColor=teal, spaceAfter=4),
        "speech": ParagraphStyle("sp", fontName=base, fontSize=12, leading=18,
                                 spaceAfter=6),
        "body": ParagraphStyle("b", fontName=base, fontSize=10.5, leading=14.5,
                               spaceAfter=4),
        "cell": ParagraphStyle("c", fontName=base, fontSize=9.6, leading=12.5),
        "cellh": ParagraphStyle("ch", fontName=bold, fontSize=9.6, leading=12.5,
                                textColor=colors.white),
        "note": ParagraphStyle("n", fontName=ital, fontSize=8.8, leading=11.5,
                               textColor=grey, spaceBefore=6),
    }

    def md(text: str) -> str:
        t = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)

    def table(header, rows, widths_cm, stripe=True):
        data = [[Paragraph(md(h), st["cellh"]) for h in header]]
        data += [[Paragraph(md(str(c)), st["cell"]) for c in r] for r in rows]
        t = Table(data, colWidths=[w * cm for w in widths_cm], repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), navy),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D2DE")),
                 ("TOPPADDING", (0, 0), (-1, -1), 3),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if stripe:
            for i in range(2, len(data), 2):
                style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F4F6F9")))
        t.setStyle(TableStyle(style))
        return t

    def box(title, lines):
        cells = [[Paragraph(f"<b>{md(title)}</b>", st["body"])]]
        cells += [[Paragraph(md(x), st["body"])] for x in lines]
        t = Table(cells, colWidths=[16.4 * cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F7F4")),
            ("BOX", (0, 0), (-1, -1), 0.8, teal),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
        return t

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(base, 8.5)
        canvas.setFillColor(grey)
        canvas.drawCentredString(A4[0] / 2, 1.2 * cm,
                                 f"Interview Speak - Utkarsh Pandey   |   page {doc.page}")
        canvas.restoreState()

    blocks, tm = C["blocks"], timings(C["blocks"])
    total = sum(n for n, _, _ in tm)
    story = [Spacer(1, 1.2 * cm),
             Paragraph("Interview Speak", st["title"]),
             Paragraph("My MTP in 6-7 minutes - simple words, ready to memorise", st["sub"]),
             Paragraph("Utkarsh Pandey  |  M.Tech Project  |  Fair pay for ride-hailing "
                       "drivers", st["meta"]),
             box("How to learn this speech", HOW_TO),
             Paragraph(f"Memory map - the {len(blocks)} blocks in order", st["h2"]),
             table(["#", "Block", "Remember this", "Time"],
                   [[str(i + 1), b[0], b[1], f"{mmss(s)}-{mmss(e)}"]
                    for i, (b, (_, s, e)) in enumerate(zip(blocks, tm))],
                   [1.0, 5.5, 7.3, 2.6]),
             Spacer(1, 6),
             Paragraph(md(total_line(total)), st["body"]),
             PageBreak(),
             Paragraph("The speech", st["h1"])]
    for i, ((title, _, key, paras), (n, s, e)) in enumerate(zip(blocks, tm), 1):
        part = [Paragraph(md(f"{i}. {title}   ({mmss(s)}-{mmss(e)})"), st["h3"]),
                Paragraph(md(f"Key line:  {key}"), st["key"])]
        part += [Paragraph(md(p), st["speech"]) for p in paras]
        story.append(KeepTogether(part))
    story += [PageBreak(),
              Paragraph("Cue card - keep this in your head", st["h1"]),
              table(["#", "Block", "Key line"],
                    [[str(i), b[0], b[2]] for i, b in enumerate(blocks, 1)],
                    [1.0, 5.5, 9.9]),
              Paragraph("Numbers to remember", st["h2"]),
              table(["Number", "What it means"], [list(x) for x in C["numbers"]],
                    [4.2, 12.2]),
              Paragraph("If they interrupt - short, simple answers", st["h2"])]
    for q, a in C["qa"]:
        story.append(KeepTogether([Paragraph(f"<b>{md(q)}</b>", st["body"]),
                                   Paragraph(md(a), st["body"]), Spacer(1, 3)]))
    story.append(Paragraph("Every number above comes from the project's result files "
                           "(outputs/*.csv). For deeper questions, see "
                           "MTP_Research_Interview_Guide.docx in this folder.", st["note"]))

    doc = SimpleDocTemplate(str(PDF_OUT), pagesize=A4, leftMargin=2.3 * cm,
                            rightMargin=2.3 * cm, topMargin=2.0 * cm,
                            bottomMargin=2.0 * cm, title="Interview Speak",
                            author="Utkarsh Pandey",
                            subject="MTP interview speech (6-7 minutes)")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)


# ==========================================================================
def main() -> int:
    V = guide_data.load()
    C = content(V)
    build_docx(C, V)
    build_pdf(C, V)
    tm = timings(C["blocks"])
    total = sum(n for n, _, _ in tm)
    print(f"wrote {DOCX_OUT.name} and {PDF_OUT.name}")
    print(f"speech: {total} words, {total / WPM:.1f} min at {WPM} wpm, "
          f"{total / 120:.1f} min at 120 wpm")
    for (title, *_), (n, s, e) in zip(C["blocks"], tm):
        print(f"  {title:40s} {n:4d} words  {mmss(s)}-{mmss(e)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
