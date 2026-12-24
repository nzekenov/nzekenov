# /// script
# requires-python = ">=3.11"
# dependencies = ["contourpy", "fonttools", "numpy", "uharfbuzz"]
# ///
"""Draw the profile: uv run tools/gen.py

GitHub images cannot load fonts, so letters are drawn as shapes from TeX Gyre Heros, a free Helvetica.
Every picture has a wide and a narrow (phone) layout, each in light and dark.
terrain.json is made by terrain.py.
"""
import json
from html import escape
from pathlib import Path

import contourpy
import numpy as np
import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
THEMES = {"light": dict(ink="#1B1F1E", soft="#66706E", line="#D3D8D6", low=(150, 190, 184), high=(140, 98, 40)),
          "dark": dict(ink="#ECEAE4", soft="#8D959E", line="#39424C", low=(38, 84, 92), high=(228, 190, 142))}
WIDE, NARROW = 1000, 480


class Face:
    def __init__(self, file):
        path = ROOT / "tools/fonts" / file
        self.tt = TTFont(path)
        self.glyphs, self.names = self.tt.getGlyphSet(), self.tt.getGlyphOrder()
        self.hb = hb.Font(hb.Face(path.read_bytes()))

    def shape(self, s, track=0.0):
        """Glyph names with positions, and the width, in thousandths of the font size."""
        buf = hb.Buffer()
        buf.add_str(s)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, {"kern": True, "liga": False})
        x, out = 0, []
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            assert info.codepoint, f"the font has no glyph for something in {s!r}"
            out.append((self.names[info.codepoint], x + pos.x_offset))
            x += pos.x_advance + track
        return out, x - track

    def outline(self, name):
        pen = SVGPathPen(self.glyphs, ntos=lambda v: str(round(v)))
        self.glyphs[name].draw(pen)
        return pen.getCommands()


FACES = {"r": Face("heros-regular.otf")}


def tracking(size):
    return -38 if size > 80 else -28 if size > 32 else -12 if size > 22 else 0


def width(s, size, face="r"):
    return FACES[face].shape(s, tracking(size))[1] * size / 1000


class Sheet:
    def __init__(self, narrow, t):
        self.narrow, self.t, self.w = narrow, t, NARROW if narrow else WIDE
        self.used, self.out = {}, []

    def text(self, x, y, s, size, color="ink", face="r", right=False):
        run, w = FACES[face].shape(s, tracking(size))
        k = size / 1000
        if right:
            x -= w * k
        uses = []
        for name, gx in run:
            d = FACES[face].outline(name)
            if d:
                key = self.used.setdefault((face, name), (f"g{len(self.used)}", d))[0]
                uses.append(f'<use href="#{key}" x="{gx:.0f}"/>')
        self.out.append(f'<g fill="{self.t[color]}" transform="translate({x:.2f} {y:.2f}) scale({k:.4f} {-k:.4f})">{"".join(uses)}</g>')

    def para(self, x, y, s, size, measure, color="ink", lead=1.4):
        line = ""
        for word in s.split() + [None]:
            if word and width(f"{line} {word}".strip(), size) <= measure:
                line = f"{line} {word}".strip()
                continue
            self.text(x, y, line, size, color)
            y, line = y + size * lead, word
        return y

    def rule(self, y, x=0, end=None):
        self.path(f"M{x} {y}H{end or self.w}", "line", 1)

    def path(self, d, color="ink", stroke=1.5, extra=""):
        self.out.append(f'<path d="{d}" fill="none" stroke="{self.t[color]}" stroke-width="{stroke}" {extra}/>')

    def dot(self, x, y, r, color="ink", extra=""):
        self.out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{self.t[color]}" {extra}/>')

    def arrow(self, x, y, s=12):
        self.path(f"M{x-s} {y}L{x} {y-s}M{x-s+2} {y-s}H{x}V{y-2}", "ink", 1.5)

    def svg(self, h):
        defs = "".join(f'<path id="{k}" d="{d}"/>' for k, d in self.used.values())
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{h:.0f}" viewBox="0 0 {self.w} {h:.0f}">'
                f'<defs>{defs}</defs>{"".join(self.out)}</svg>\n')


# ------------------------------------------------------------------ map
def contours(a, w, h, left, top, scale, hole):
    """Lines of equal height, leaving a rectangle free for the name."""
    data = json.loads((ROOT / "tools/terrain.json").read_text())
    z = np.array(data["metres"])
    rows, cols = z.shape
    gen = contourpy.contour_generator(np.arange(cols) * scale - left, np.arange(rows) * scale - top, z)
    # Half even steps, half equal shares of the ground, so the plain is not left empty.
    share = np.linspace(0.01, 0.995, LEVELS)
    levels = .5 * (z.min() + share * (z.max() - z.min())) + .5 * np.quantile(z, share)
    a.out.append(f'<clipPath id="map"><path d="M0 0H{w}V{h}H{hole[0]}V{hole[1]}H0Z"/></clipPath><g clip-path="url(#map)" fill="none" stroke-width="1.15">')
    for i, level in enumerate(levels):
        d = ""
        for line in gen.lines(level):
            if np.hypot(*np.diff(line, axis=0).T).sum() < 45:
                continue
            q = np.rint(line * 10).astype(int)
            steps = np.diff(q, axis=0)
            d += f"M{q[0][0]/10:g} {q[0][1]/10:g}l" + " ".join(f"{x/10:g} {y/10:g}" for x, y in steps if x or y)
        f = i / (LEVELS - 1)
        rgb = ",".join(str(round(p + (q - p) * f)) for p, q in zip(a.t["low"], a.t["high"]))
        a.out.append(f'<path d="{d}" stroke="rgb({rgb})"/>')
    a.out.append("</g>")
    return data["city"][0] * cols * scale - left, data["city"][1] * rows * scale - top


LEVELS = 22


def opening(a):
    if a.narrow:
        h, size, hole = 560, 54, (420, 420)
        contours(a, a.w, h, 330, 20, 3.4, hole)
        a.text(-2, 482, "Nurassyl Zekenov", size)
        a.text(0, 524, "Software engineer, Astana", 23, "soft")
        return a.svg(h)
    h, size, hole = 560, 54, (430, 446)
    contours(a, a.w, h, 0, 20, WIDE / 299, hole)
    a.text(-3, 512, "Nurassyl Zekenov", size)
    a.text(0, 548, "Software engineer, Astana", 20, "soft")
    return a.svg(h)


# ------------------------------------------------------------------ work
WORK = [("Document signing", "Companies send documents, people sign them with Kazakhstan’s national digital signature, and the "
         "service checks every signature.", "Python, Django, Java", "Work, 2026"),
        ("Parts procurement", "How a railway company buys locomotive parts, from a depot’s request to matching what was delivered.",
         "Python, Django, pandas", "Work in a team, since 2024"),
        ("Flying without GPS", "A simulated drone loses GPS and finds its way with a camera and an old satellite map.",
         "Python, PX4, PyTorch", "Personal, in progress")]
COLUMN, MEASURE = 343, 314


def work(a):
    if a.narrow:
        y = 1
        for title, text, tools, when in WORK:
            a.rule(y)
            a.text(-1, y + 46, title, 32)
            end = a.para(0, y + 84, text, 22, a.w, "soft")
            a.text(0, end + 12, when, 19)
            a.text(0, end + 40, tools, 19, "soft")
            y = round(end + 84)
        return a.svg(y - 30)
    ends = []
    for i, (title, text, tools, when) in enumerate(WORK):
        x = i * COLUMN
        a.rule(1, x, x + MEASURE)
        a.text(x - 1, 38, title, 27)
        ends.append(a.para(x, 72, text, 18.5, MEASURE - 8, "soft"))
    for i, (title, text, tools, when) in enumerate(WORK):
        a.text(i * COLUMN, max(ends) + 12, when, 17)
        a.text(i * COLUMN, max(ends) + 37, tools, 17, "soft")
    return a.svg(max(ends) + 46)


# ------------------------------------------------------------------ the climb
def climb(a):
    """Every commit since November 2023 added up, month by month."""
    days = json.loads((ROOT / "activity.local.json").read_text())["days"]
    months = [f"{y}-{m:02d}" for y in range(2023, 2027) for m in range(1, 13)][10:]
    total, sums = 0, [0]
    for month in months:
        total += sum(n for day, n in days.items() if day.startswith(month))
        sums.append(total)
    a.rule(1)
    a.text(-1, 46 if a.narrow else 38, f"{total:,} commits", 32 if a.narrow else 27)
    note = "Running total since November 2023, work and personal"
    a.text(0, 78, note, 19, "soft") if a.narrow else a.text(a.w, 36, note, 17, "soft", right=True)
    base, tall = (290, 180) if a.narrow else (270, 200)
    pts = [(i * a.w / (len(sums) - 1), base - n / total * tall) for i, n in enumerate(sums)]
    d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts)
    warm, cool = ("rgb({},{},{})".format(*a.t[k]) for k in ("high", "low"))
    a.out.append(f'<linearGradient id="up" gradientUnits="userSpaceOnUse" x1="0" y1="{base}" x2="0" y2="{base - tall}">'
                 f'<stop stop-color="{cool}"/><stop offset="1" stop-color="{warm}"/></linearGradient><clipPath id="under"><path d="{d}V{base}H0Z"/></clipPath>')
    step = tall / 16
    lines = "".join(f"M0 {base - step * k:.1f}H{a.w}" for k in range(1, 16))
    a.out.append(f'<path d="{lines}" clip-path="url(#under)" stroke="url(#up)" stroke-width="1" stroke-opacity=".6"/>'
                 f'<path d="{d}" fill="none" stroke="url(#up)" stroke-width="2" stroke-linejoin="round"/>')
    a.rule(base + .5)
    for i, month in enumerate(months):
        if month.endswith("-01"):
            a.text(pts[i][0], base + 25, month[:4], 17, "soft")
    return a.svg(base + 34)


# ------------------------------------------------------------------ lists
GH = "https://github.com/"
ALSO = [("Maintenance and warehouse", "Locomotive repairs, parts and QR labels, for work", None),
        ("PDF signing tools", "Two earlier apps for work, 2023 to 2024", None),
        ("Report mailer", "Scheduled Excel reports sent by email, for work", None),
        ("higgsfield-video-engineer", "Open pull request: render on the GPU on Linux", GH + "higgsfield-ai/higgsfield-video-engineer/pull/16"),
        ("distributed_poker", "Texas hold’em for friends on one network", GH + "nzekenov/distributed_poker"),
        ("railways", "3,500 locomotive parts as a searchable tree", GH + "nzekenov/railways"),
        ("indoor-exploration-tb4", "TurtleBot 4 in simulation, first milestone of six", GH + "nzekenov/indoor-exploration-tb4")]


def row(a, title, note, link):
    a.rule(1)
    if a.narrow:
        a.text(0, 36, title, 24)
        a.text(0, 66, note, 20, "soft")
        if link:
            a.arrow(a.w - 2, 34)
        return a.svg(86)
    a.text(0, 34, title, 20)
    a.text(COLUMN, 34, note, 20, "soft")
    if link:
        a.arrow(a.w - 2, 34)
    return a.svg(50)


# Only LinkedIn is a link. The others are drawn as shapes, and their text stays in contacts.local.json,
# which git ignores, so bots find nothing to read.
LINKEDIN = "https://www.linkedin.com/in/nzekenov"


CREDIT = ("The map is the ground around Oskemen, East Kazakhstan. Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and "
          "© Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA; all rights reserved.")


def main():
    pics = {"map": (opening, "Nurassyl Zekenov, software engineer, Astana. Behind the name, a contour map of the ground around Oskemen", None),
            "work": (work, " ".join(f"{t}: {d} {tools}. {when}." for t, d, tools, when in WORK), None)}
    pics["climb"] = (climb, "Running total of commits since November 2023, work and personal", None)
    for i, r in enumerate(ALSO, 1):
        pics[f"also-{i}"] = (lambda a, r=r: row(a, *r), f"{r[0]}: {r[1]}", r[2])
    for i, (label, value) in enumerate(json.loads((ROOT / "contacts.local.json").read_text()), 1):
        link = LINKEDIN if label == "LinkedIn" else None
        pics[f"contact-{i}"] = (lambda a, r=(label, value, link): row(a, *r), "LinkedIn" if link else "Contact, shown as a picture", link)

    out = ROOT / "assets"
    for old in out.glob("*.svg"):
        old.unlink()
    parts = []
    for key, (draw, alt, link) in pics.items():
        for size in ("wide", "narrow"):
            for theme, t in THEMES.items():
                (out / f"{key}-{size}-{theme}.svg").write_text(draw(Sheet(size == "narrow", t)))
        phone = "(max-width: 600px)"
        dark = "(prefers-color-scheme: dark)"
        s = (f'<picture><source media="{phone} and {dark}" srcset="assets/{key}-narrow-dark.svg">'
             f'<source media="{phone}" srcset="assets/{key}-narrow-light.svg"><source media="{dark}" srcset="assets/{key}-wide-dark.svg">'
             f'<img src="assets/{key}-wide-light.svg" alt="{escape(alt)}" width="100%"></picture>')
        parts.append(f'<a href="{link}">{s}</a>' if link else s)
    gap = {"work", "climb", "also-1", "contact-1"}
    (ROOT / "README.md").write_text("\n".join(("<br><br>\n\n" if k in gap else "\n") + p for k, p in zip(pics, parts)).lstrip() + f"\n<br><br>\n\n<sub>{CREDIT}</sub>\n")


if __name__ == "__main__":
    main()
