"""StitchHaven symbol test sheet: 100 DMC colours, one symbol each, real-size test grids.

Prototype from planning (Dec 2026). Usage:
    python tools/make_symbol_chart.py DMC_CSV OUT_PDF
DMC_CSV columns: dmc,name,hex,red,green,blue (e.g. exported from github.com/sharlagelfand/dmc, MIT).
Needs: reportlab, colour-science, numpy, DejaVu fonts (fonts-dejavu-core).
DejaVu Sans Bold stands in for the planned StitchHaven Symbols font.
"""
import csv, random, sys
import numpy as np
import colour
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.units import inch

FONT_DIR = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("Sym", FONT_DIR + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Txt", FONT_DIR + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("TxtB", FONT_DIR + "DejaVuSans-Bold.ttf"))

# ---- Symbols: (glyph, family, tier). Order = preference within tier. ----
S = []
def add(glyphs, fam, tier):
    for g in glyphs:
        S.append((g, fam, tier))
# Tier 1: bold plain shapes, then outlines
add("■", "square", 1); add("●", "circle", 1); add("▲", "triangle", 1); add("◆", "diamond", 1)
add("★", "star", 1); add("♥", "heart", 1); add("♣", "club", 1); add("♠", "spade", 1)
add("✚", "plus", 1); add("▬", "hbar", 1); add("▮", "vbar", 1); add("✿", "flower", 1)
add("☀", "sun", 1); add("♪", "note", 1); add("⌂", "house", 1); add("⚑", "flag", 1)
add("☁", "cloud", 1); add("☂", "umbrella", 1); add("✦", "spark", 1); add("◢", "corner", 1)
add("□", "square", 1); add("○", "circle", 1); add("△", "triangle", 1); add("◇", "diamond", 1)
add("☆", "star", 1); add("♡", "heart", 1); add("♧", "club", 1); add("♤", "spade", 1)
add("▭", "hbar", 1); add("▯", "vbar", 1); add("✧", "spark", 1)
# Tier 2: partial / patterned shapes and signs
add("▣◧◩▤▥▦▧", "square", 2); add("◉◎◐", "circle", 2); add("◈", "diamond", 2); add("◭", "triangle", 2)
add("⊕⊗⊙⊘", "circlesign", 2); add("⊞⊠⊡", "boxsign", 2)
add("≡", "lines", 2); add("∞", "loop", 2); add("#", "hash", 2); add("%", "sign", 2); add("&", "sign2", 2)
add("@", "at", 2); add("=", "lines2", 2); add("♫", "note", 2); add("☺", "face", 2)
# Tier 3: letters and digits, confusable ones removed (no O 0 I l 1 6 9 b d p q X x)
add("ABCDEFGHJKLMNPRSTUVWYZ", "letter", 3); add("234578", "digit", 3)
add("aehkmnrst", "lower", 3); add("ΩΣΦΨ", "greek", 3)
assert len(S) == 100, len(S)
assert len(set(g for g, _, _ in S)) == 100

# ---- Pick 100 DMC colours spread across the range (farthest-point in Lab) ----
rows = list(csv.DictReader(open(sys.argv[1])))
rgb = np.array([[float(r["red"]), float(r["green"]), float(r["blue"])] for r in rows]) / 255
lab = colour.XYZ_to_Lab(colour.sRGB_to_XYZ(rgb))
def de(a, b):
    return colour.delta_E(a, b, method="CIE 2000")
chosen = [int(np.argmin(lab[:, 0]))]  # start from the darkest
dist = de(lab, lab[chosen[0]])
while len(chosen) < 100:
    i = int(np.argmax(dist)); chosen.append(i)
    dist = np.minimum(dist, de(lab, lab[i]))
cols = [dict(dmc=rows[i]["dmc"], name=rows[i]["name"], rgb=rgb[i], lab=lab[i]) for i in chosen]

# ---- Assign symbols: look-alikes (dE < 15) never share a shape family ----
# Most "crowded" colours (most look-alikes) pick first so they get the clearest symbols.
n = len(cols)
D = np.array([[de(cols[a]["lab"], cols[b]["lab"]) for b in range(n)] for a in range(n)])
near = [[b for b in range(n) if b != a and D[a, b] < 15] for a in range(n)]
order = sorted(range(n), key=lambda a: -len(near[a]))
free = list(S); assigned = {}
for a in order:
    banned = {assigned[b][1] for b in near[a] if b in assigned}
    pick = next((s for s in free if s[1] not in banned), free[0])
    assigned[a] = pick; free.remove(pick)
for a in range(n):
    cols[a]["sym"], cols[a]["fam"], cols[a]["tier"] = assigned[a]
clashes = sum(1 for a in range(n) for b in near[a] if cols[a]["fam"] == cols[b]["fam"]) // 2
min_de = min(D[a, b] for a in range(n) for b in range(n) if a != b)

def dmc_key(c):
    d = c["dmc"]
    return (0, int(d)) if d.isdigit() else (1, d)
cols.sort(key=dmc_key)

def ink_for(c):  # black or white symbol on the thread colour
    return (0, 0, 0) if c["lab"][0] > 55 else (1, 1, 1)

# ---- PDF ----
W, H = letter
M = 0.5 * inch
pdf = canvas.Canvas(sys.argv[2], pagesize=letter)
pdf.setTitle("StitchHaven symbol test sheet - 100 DMC colours")
pdf.setAuthor("StitchHaven")

def header(title, sub):
    pdf.setFont("TxtB", 15); pdf.drawString(M, H - M - 6, title)
    pdf.setFont("Txt", 8.5); pdf.setFillGray(0.3)
    y = H - M - 22
    for line in sub:
        pdf.drawString(M, y, line); y -= 11
    pdf.setFillGray(0)
    return y

def footer(p):
    pdf.setFont("Txt", 7); pdf.setFillGray(0.45)
    pdf.drawString(M, M - 14, "StitchHaven symbol test sheet | font: DejaVu Sans Bold | DMC colours: sharlagelfand/dmc (MIT), approximate")
    pdf.drawRightString(W - M, M - 14, f"Page {p}")
    pdf.setFillGray(0)

# Pages 1-2: key, 2 columns x 25 rows per page
page = 1
per_page = 50
for start in range(0, 100, per_page):
    y0 = header("Symbol key - 100 DMC colours" + (" (continued)" if start else ""),
                ["Each thread gets one symbol. Colours closer than Delta E 15 never share a shape family.",
                 f"Closest pair of colours on this sheet: Delta E {min_de:.1f}.  Look-alike pairs sharing a family: {clashes}.  "
                 "Sorted by DMC number."] if start == 0 else ["Sorted by DMC number."])
    rowh = (y0 - 14 - M) / 25
    colw = (W - 2 * M) / 2
    for k, c in enumerate(cols[start:start + per_page]):
        cx = M + (k // 25) * colw
        cy = y0 - 14 - (k % 25 + 1) * rowh
        box = rowh * 0.82
        # symbol on white
        pdf.setStrokeGray(0.6); pdf.setLineWidth(0.5)
        pdf.rect(cx, cy, box, box, stroke=1, fill=0)
        pdf.setFont("Sym", box * 0.72); pdf.setFillGray(0)
        pdf.drawCentredString(cx + box / 2, cy + box * 0.2, c["sym"])
        # symbol on colour
        sx = cx + box + 4
        pdf.setFillColorRGB(*c["rgb"]); pdf.rect(sx, cy, box, box, stroke=1, fill=1)
        pdf.setFillColorRGB(*ink_for(c))
        pdf.drawCentredString(sx + box / 2, cy + box * 0.2, c["sym"])
        # text
        pdf.setFillGray(0); pdf.setFont("TxtB", 9)
        pdf.drawString(sx + box + 7, cy + box * 0.3, c["dmc"])
        pdf.setFont("Txt", 8.5)
        pdf.drawString(sx + box + 42, cy + box * 0.3, c["name"][:34])
        pdf.setFont("Txt", 6.5); pdf.setFillGray(0.5)
        pdf.drawRightString(cx + colw - 10, cy + box * 0.3, f"T{c['tier']}")
        pdf.setFillGray(0)
    footer(page); pdf.showPage(); page += 1

# Real-size grid helper
def grid(x, y, count, cells, colour_mode=False, label=""):
    """cells: 2D list of col-indices or None. (x, y) = top-left. count = squares per inch."""
    cs = inch / count
    nr, nc = len(cells), len(cells[0])
    for r in range(nr):
        for q in range(nc):
            c = cells[r][q]
            if c is None:
                continue
            gx, gy = x + q * cs, y - (r + 1) * cs
            if colour_mode:
                pdf.setFillColorRGB(*c["rgb"]); pdf.rect(gx, gy, cs, cs, stroke=0, fill=1)
                pdf.setFillColorRGB(*ink_for(c))
            else:
                pdf.setFillGray(0)
            pdf.setFont("Sym", cs * 0.72)
            pdf.drawCentredString(gx + cs / 2, gy + cs * 0.2, c["sym"])
    # grid lines: thin every square, bold every 10
    for i in range(nc + 1):
        pdf.setLineWidth(0.9 if i % 10 == 0 else 0.25); pdf.setStrokeGray(0 if i % 10 == 0 else 0.55)
        pdf.line(x + i * cs, y, x + i * cs, y - nr * cs)
    for j in range(nr + 1):
        pdf.setLineWidth(0.9 if j % 10 == 0 else 0.25); pdf.setStrokeGray(0 if j % 10 == 0 else 0.55)
        pdf.line(x, y - j * cs, x + nc * cs, y - j * cs)
    pdf.setFillGray(0); pdf.setFont("TxtB", 8.5)
    pdf.drawString(x, y + 5, label)
    return y - nr * cs

block = [[cols[r * 10 + q] for q in range(10)] for r in range(10)]

# Page 3: all 100 symbols at real chart sizes
y0 = header("Real-size print test - all 100 symbols",
            ["Print at 100% / Actual size (not 'fit to page'). Each block is the same 100 symbols, 10 x 10, in key order.",
             "Check: can every symbol be told apart at 14 and 18 count? Note any pairs that blur together.",
             "Bottom: a random 40 x 30 mix of all 100 symbols, like the busiest part of a real chart."])
y = y0 - 22
gx = M
yb = grid(gx, y, 11, block, label="11 count")
grid(gx + 1.5 * inch, y, 14, block, label="14 count")
grid(gx + 2.85 * inch, y, 18, block, label="18 count")
grid(gx + 4.2 * inch, y, 14, block, colour_mode=True, label="14 count on colour")
# Mixed random area: realistic scanning test
rng = random.Random(7)
mixed = [[rng.choice(cols) for _ in range(40)] for _ in range(30)]
y2 = yb - 0.45 * inch
grid(M, y2, 14, mixed, label="Busy-area mix, 14 count")
grid(M + 3.6 * inch, y2, 14, mixed, colour_mode=True, label="Same area, symbol on colour")
footer(page); pdf.showPage(); page += 1

# Page 4: look-alike pairs check
y0 = header("Look-alike check - the 24 most similar colour pairs",
            ["Threads that look alike must get clearly different symbols. Each row: the two threads, their symbols, and how different they look.",
             "Delta E under about 5 = hard to tell apart on screen; under 15 = similar enough that their symbols must differ in shape."])
pairs = sorted(((D2, a, b) for a in range(n) for b in range(a + 1, n)
                for D2 in [de(cols[a]["lab"], cols[b]["lab"])]), key=lambda t: t[0])[:24]
rowh = 0.36 * inch; y = y0 - 18
for k, (dval, a, b) in enumerate(pairs):
    cx = M + (k // 12) * (W - 2 * M) / 2
    cy = y - (k % 12 + 1) * rowh * 1.55
    box = rowh
    for j, c in enumerate((cols[a], cols[b])):
        bx = cx + j * (box * 2 + 52)
        pdf.setStrokeGray(0.6); pdf.setLineWidth(0.5)
        pdf.setFillColorRGB(*c["rgb"]); pdf.rect(bx, cy, box, box, stroke=1, fill=1)
        pdf.setFillColorRGB(*ink_for(c)); pdf.setFont("Sym", box * 0.72)
        pdf.drawCentredString(bx + box / 2, cy + box * 0.2, c["sym"])
        pdf.setFillGray(0); pdf.rect(bx + box + 3, cy, box, box, stroke=1, fill=0)
        pdf.drawCentredString(bx + box * 1.5 + 3, cy + box * 0.2, c["sym"])
        pdf.setFont("TxtB", 8); pdf.drawString(bx, cy - 9, c["dmc"])
    pdf.setFont("Txt", 8.5)
    pdf.drawString(cx + box * 4 + 112, cy + box * 0.35, f"ΔE {dval:.1f}")
footer(page); pdf.showPage()
pdf.save()
print("min dE", round(min_de, 2), "clashes", clashes)
print("tiers used:", {t: sum(1 for c in cols if c["tier"] == t) for t in (1, 2, 3)})
