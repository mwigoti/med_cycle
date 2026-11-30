"""Build the MedCycle 9-slide PDF with Ghostscript from vector PostScript."""
from pathlib import Path
import subprocess
import textwrap

ROOT = Path(__file__).resolve().parent
PS = ROOT / "medcycle-pitch-deck.ps"
PDF = ROOT / "medcycle-pitch-deck.pdf"
ORANGE = (0.94, 0.32, 0.12)
DARK = (0.15, 0.16, 0.17)
INK = (0.17, 0.18, 0.20)
GRAY = (0.40, 0.43, 0.46)
LIGHT = (0.973, 0.978, 0.982)
LINE = (0.88, 0.89, 0.90)


def color(rgb):
    return "%.3f %.3f %.3f setrgbcolor" % rgb


def txt(x, y, value, size=12, bold=False, rgb=INK):
    font = "Helvetica-Bold" if bold else "Helvetica"
    safe = str(value).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"gsave {color(rgb)} {x} {540-y} translate /{font} findfont {size} scalefont setfont 0 0 moveto ({safe}) show grestore"


def paragraph(x, y, value, width=58, size=12, leading=17, rgb=GRAY, bold=False):
    lines = textwrap.wrap(value, width=width, break_long_words=False)
    return "\n".join(txt(x, y + i * leading, line, size, bold, rgb) for i, line in enumerate(lines))


def rect(x, y, w, h, rgb, stroke=None):
    op = f"gsave {color(rgb)} newpath {x} {540-y-h} moveto {w} 0 rlineto 0 {h} rlineto {-w} 0 rlineto closepath fill"
    if stroke:
        op += f" {color(stroke)} newpath {x} {540-y-h} moveto {w} 0 rlineto 0 {h} rlineto {-w} 0 rlineto closepath stroke"
    return op + " grestore"


def line(x1, y1, x2, y2, rgb=LINE, width=1):
    return f"gsave {color(rgb)} {width} setlinewidth newpath {x1} {540-y1} moveto {x2} {540-y2} lineto stroke grestore"


def circle(cx, cy, r, rgb):
    return f"gsave {color(rgb)} newpath {cx} {540-cy} {r} 0 360 arc fill grestore"


def brand(dark=False, page=""):
    fg = (1, 1, 1) if dark else INK
    parts = [rect(56, 33, 25, 25, ORANGE)]
    parts += [rect(61, 43, 15, 4, (1, 1, 1)), rect(66, 38, 4, 14, (1, 1, 1))]
    parts.append(txt(91, 51, "medcycle", 15, True, fg))
    parts.append(txt(842, 49, page.upper(), 9, True, (0.74, 0.76, 0.77) if dark else (0.52, 0.55, 0.58)))
    return "\n".join(parts)


def footer(n, dark=False):
    fg = (0.68, 0.69, 0.70) if dark else (0.58, 0.60, 0.62)
    return [line(56, 504, 904, 504, (0.32, 0.33, 0.34) if dark else LINE),
            txt(56, 526, "MedCycle | Health resource intelligence", 9, False, fg),
            txt(852, 526, f"{n:02d} / 09", 9, True, fg)]


def header(page, kicker, title, subtitle="", dark=False):
    bg = DARK if dark else LIGHT
    fg = (1, 1, 1) if dark else INK
    sub = (0.81, 0.82, 0.83) if dark else GRAY
    parts = [rect(0, 0, 960, 540, bg), brand(dark, page)]
    if not dark:
        parts.append(circle(920, 8, 150, (0.986, 0.946, 0.925)))
    parts += [txt(56, 110, kicker.upper(), 10, True, ORANGE), paragraph(56, 158, title, 52, 30, 36, fg, True)]
    if subtitle:
        parts.append(paragraph(56, 216, subtitle, 92, 13, 18, sub))
    return parts


def card(x, y, w, h, title, body, index="", accent=ORANGE):
    return [rect(x, y, w, h, (1, 1, 1), LINE), txt(x+17, y+28, index, 10, True, accent),
            paragraph(x+17, y+56, title, 30, 15, 18, INK, True),
            paragraph(x+17, y+98, body, max(24, int(w/7.2)), 11, 15, GRAY)]


pages = []

# 1. Cover
p = [rect(0, 0, 960, 540, DARK), circle(861, 104, 207, (0.22, 0.20, 0.19)), brand(True, "Pitch deck | 2026")]
p += [txt(58, 147, "HEALTH RESOURCE INTELLIGENCE", 11, True, ORANGE),
      txt(58, 222, "The right resource.", 43, True, (1, 1, 1)),
      txt(58, 274, "The right place.", 43, True, ORANGE),
      txt(58, 326, "The right time.", 43, True, (1, 1, 1)),
      paragraph(60, 374, "A decision-support platform to make essential health supplies more visible, movable and accountable.", 66, 17, 23, (0.82, 0.83, 0.84)),
      rect(60, 411, 52, 4, ORANGE), rect(60, 433, 260, 27, (0.25, 0.25, 0.26)),
      txt(74, 451, "KENYA  |  NIGERIA  |  BUILT TO SCALE", 9, True, (1, 1, 1)),
      paragraph(60, 484, "Prototype today; live integrations and measured outcomes require pilot validation.", 90, 9, 12, (0.72, 0.74, 0.75))]
p += footer(1, True); pages.append(p)

# 2. Problem
p = header("The problem", "A fragmented operating picture", "Need and supply are hard to see together.", "Planning teams often work across disconnected stock reports, expiry records and transport information.")
p += card(56, 290, 266, 164, "Shortages appear late", "Inconsistent reporting makes it difficult to spot low stock early and direct attention where it is most needed.", "01")
p += card(347, 290, 266, 164, "Usable stock can expire", "Surplus at one facility may remain invisible while another facility needs the same item.", "02")
p += card(638, 290, 266, 164, "Routes change the answer", "Distance, road access and delivery timing affect whether a redistribution plan is practical.", "03")
p += [txt(57, 481, "One decision", 19, True, ORANGE), txt(178, 481, "requires a shared view of stock, need, location and movement.", 13, False, GRAY)]
p += footer(2); pages.append(p)

# 3. Solution
p = header("The solution", "Connect signals to action", "One operational picture - from stock signal to accountable movement.", "MedCycle brings facility, inventory, demand and geography into a common decision workflow.")
steps = [("01", "Connect", "Authorised data sources"), ("02", "Validate", "Quality and freshness"), ("03", "Prioritise", "Signals for review"), ("04", "Recommend", "Supply, need and routes"), ("05", "Approve", "Authorised people decide"), ("06", "Learn", "Track verified outcomes")]
sx, sy, sw, gap = 56, 306, 128, 14
for i, (number, title, body) in enumerate(steps):
    x = sx + i * (sw + gap)
    p += [rect(x, sy, sw, 125, (1,1,1), LINE), txt(x+14, sy+24, number, 10, True, ORANGE),
          txt(x+14, sy+56, title, 14, True, INK), paragraph(x+14, sy+81, body, 18, 10, 13, GRAY)]
    if i < 5:
        p.append(txt(x+sw+2, sy+70, ">", 16, True, ORANGE))
p += [rect(56, 453, 848, 30, (0.99, 0.94, 0.91)), txt(70, 473, "Decision support only: recommendations do not move stock or replace local protocols.", 11, True, (0.58, 0.29, 0.20))]
p += footer(3); pages.append(p)

# 4. Product
p = header("The product", "A practical operations workspace", "From scattered records to a clearer next step.", "Modular tools for supply teams, planners and public health analysts.")
features = ["Facility and stock map", "Shortage and expiry alerts", "Redistribution and route planning", "Forecasts and what-if scenarios", "Audit and impact reporting"]
for i, item in enumerate(features):
    y = 283 + i * 38
    p += [circle(70, y-4, 9, (1, 0.94, 0.91)), txt(67, y, "+", 11, True, ORANGE), txt(91, y, item, 14, True, INK)]
p += [rect(528, 270, 376, 184, (0.91, 0.93, 0.94), LINE),
      line(566, 419, 847, 327, (1,1,1), 7), line(584, 345, 842, 388, (1,1,1), 7),
      line(574, 411, 848, 337, ORANGE, 3), circle(577, 410, 8, ORANGE), circle(848, 337, 8, (0.03,0.50,0.55)),
      txt(548, 293, "FACILITY + ROUTE VIEW", 9, True, GRAY),
      txt(535, 478, "Illustrative interface; live facility data is not connected in the current prototype.", 9, False, GRAY)]
p += footer(4); pages.append(p)

# 5. Entry market
p = header("Market entry", "Focused entry, repeatable playbook", "Start with a defined geography and commodity basket.", "Prove the workflow in a bounded pilot before expanding across programs and countries.")
for x, code, country, subtitle in [(56,"KE","Kenya","County-first deployment"),(495,"NG","Nigeria","State-first deployment")]:
    p += [rect(x, 286, 409, 153, (1,1,1), LINE), txt(x+20, 328, code, 34, True, ORANGE),
          txt(x+100, 316, country, 17, True, INK), txt(x+100, 338, subtitle, 11, False, GRAY),
          paragraph(x+20, 373, "Potential starting point: a participating county or state program, with authorised data and selected partners.", 53, 11, 15, GRAY)]
p += [txt(57, 462, "INITIAL USE CASES", 9, True, ORANGE)]
for i, label in enumerate(["Diagnostics", "Essential medicines", "Medical supplies", "Facility visibility"]):
    x=56+i*213
    p += [rect(x, 475, 195, 25, (0.93,0.94,0.95)), txt(x+10, 492, label, 10, True, INK)]
p += footer(5); pages.append(p)

# 6. Scale
p = header("Scalability", "Country adapters, shared core", "Scale through configuration - not a rebuild.", "A shared platform can support distinct country data, administrative structures and operating rules.")
scale_rows = [("COUNTRY", "New country adapter + local policy"), ("NATIONAL", "Shared country workspace + source configuration"), ("SUBNATIONAL", "County / state workflows and permissions"), ("PILOT", "Bounded geography, commodity set and measures")]
for i, (label, desc) in enumerate(scale_rows):
    y=285+i*48; width=490-i*30; x=56+i*15
    p += [rect(x,y,width,36,(1,1,1),LINE), txt(x+12,y+23,label,9,True,ORANGE), txt(x+116,y+23,desc,11,True,INK)]
p += [rect(590, 293, 314, 174, (0.17,0.18,0.19)), txt(612, 325, "SHARED PLATFORM CORE", 10, True, ORANGE)]
for i, val in enumerate(["Common facility and inventory model", "GIS, forecasting and routing engines", "Provenance, permissions and audit"]):
    p += [circle(618, 354+i*31, 4, ORANGE), txt(632, 358+i*31, val, 11, False, (1,1,1))]
p += [paragraph(591, 489, "Scale depends on trusted data, local ownership, interoperability agreements and delivery capacity.", 52, 10, 13, GRAY)]
p += footer(6); pages.append(p)

# 7. Impact
p = header("Impact and trust", "Measure the outcome, not the intention", "A credible impact ledger - from opportunity to verification.", "Keep identified, estimated, approved, completed and verified states distinct.")
stages = [("01 - SIGNAL", "Opportunity found", "At-risk stock or unmet need identified"), ("02 - ESTIMATE", "Potential modelled", "Quantity and assumptions recorded"), ("03 - APPROVAL", "Transfer approved", "Authorised person approves"), ("04 - COMPLETE", "Transfer received", "Dispatch and receipt evidenced"), ("05 - VERIFY", "Waste prevented", "Evidence reviewed; transport emissions included")]
for i,(label,title,body) in enumerate(stages):
    x=56+i*173
    p += [rect(x, 302, 158, 135, (1,1,1), LINE), txt(x+12, 324, label, 9, True, ORANGE),
          paragraph(x+12, 361, title, 20, 13, 16, INK, True), paragraph(x+12, 400, body, 21, 10, 13, GRAY)]
p += [txt(57, 470, "TRUST BY DESIGN", 9, True, ORANGE), txt(57, 491, "Audit trail", 12, True, INK), txt(191, 491, "Data lineage", 12, True, INK), txt(336, 491, "No double counting", 12, True, INK),
      txt(552, 491, "No measured impact is claimed for the current prototype.", 10, False, GRAY)]
p += footer(7); pages.append(p)

# 8. Business
p = header("Business model", "Sustainable deployment economics", "A service model aligned to implementation and ongoing use.", "Commercial structure to validate with health system buyers and delivery partners.")
p += card(56, 285, 260, 142, "Annual platform licence", "Proposed country, program or subnational workspace subscription.", "01")
p += card(350, 285, 260, 142, "Implementation and onboarding", "Configuration, source integration, training and local support.", "02")
p += card(644, 285, 260, 142, "Optional analytics modules", "Forecasting, routing and impact measurement as needs mature.", "03")
p += [txt(57, 462, "DISCOVER", 9, True, ORANGE), txt(239, 462, "CO-DESIGN", 9, True, ORANGE), txt(445, 462, "PILOT", 9, True, ORANGE), txt(642, 462, "EXPAND", 9, True, ORANGE),
      txt(57, 484, "Map workflow", 11, False, GRAY), txt(239, 484, "Agree data + measures", 11, False, GRAY), txt(445, 484, "Validate value", 11, False, GRAY), txt(642, 484, "Replicate on evidence", 11, False, GRAY),
      paragraph(56, 500, "Proposed model, not a final pricing schedule. Procurement timelines and delivery capacity shape the route to market.", 118, 8, 10, GRAY)]
p += footer(8); pages.append(p)

# 9. Ask
p = [rect(0,0,960,540,DARK), brand(True,"The ask")]
p += [txt(58, 121, "BUILD THE FIRST PROOF POINT", 10, True, ORANGE),
      paragraph(58, 176, "Help us design a trusted operational pilot.", 38, 36, 42, (1,1,1), True),
      paragraph(60, 267, "MedCycle is seeking health system and implementation partners to test whether better resource visibility can support better decisions.", 51, 15, 21, (0.82,0.83,0.84)),
      rect(60, 342, 52, 4, ORANGE), rect(60, 365, 380, 30, (0.25,0.25,0.26)),
      txt(74, 385, "PILOT PARTNERS  |  AUTHORISED DATA  |  SUPPORT", 9, True, (1,1,1))]
for i,(a,b) in enumerate([("01 - ALIGN","Choose one real workflow and accountable owner."),("02 - CONNECT","Secure authorised data and validate quality."),("03 - MEASURE","Set baseline and user-centred success criteria."),("04 - LEARN","Evaluate results before deciding to scale.")]):
    y=188+i*57
    p += [txt(552,y,a,10,True,ORANGE), paragraph(665,y,b,31,11,15,(0.91,0.92,0.93))]
p += [paragraph(60, 453, "Pilot geography, commodity basket and success measures should be agreed with participating authorities.", 78, 9, 12, (0.70,0.72,0.73))]
p += footer(9,True); pages.append(p)

out = ["%!PS-Adobe-3.0", "%%BoundingBox: 0 0 960 540", "%%Pages: 9", "%%EndComments"]
for idx, commands in enumerate(pages, 1):
    out += [f"%%Page: {idx} {idx}", "<< /PageSize [960 540] >> setpagedevice", *commands, "showpage"]
out.append("%%EOF")
PS.write_text("\n".join(out), encoding="ascii")
subprocess.run(["gs", "-q", "-dBATCH", "-dNOPAUSE", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.5",
                f"-sOutputFile={PDF}", str(PS)], check=True)
print(PDF)
