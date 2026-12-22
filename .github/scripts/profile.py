"""Generate the animated SVG cards used in the profile README.

Every card is drawn out of contribution squares and comes in a dark and a light
version. A card builds itself, holds, clears and builds again; cards with a lot
of text hold for longer. Only CSS animations are used, so the cards play inside
a GitHub README, where scripts, web fonts and external images are not available.

Static cards (hero, about, stack, links, footer) are rebuilt from the config
below. Live cards (stats, activity, projects) use WakaTime public stats and the
GitHub API. If a live source is temporarily unavailable the existing card is
kept, so a scheduled run never breaks the profile. The output folder belongs to
this script: a card that is no longer generated is removed from it.

    python3 .github/scripts/profile.py                      rebuild the cards
    python3 .github/scripts/profile.py --avatar photo.jpg   redraw the hero portrait (needs Pillow)
"""
import hashlib
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from xml.sax.saxutils import escape, quoteattr

USER = "MZzzNn"
NAME = "Mazen Mohamed"
LOCATION = "Cairo, Egypt"
ROLES = ["Senior Flutter Developer", "Claude Certified Developer"]
TAGLINE = "6+ years · 50+ apps shipped to Google Play and the App Store"
# The about card reads like `git log --graph`, newest first: (lane, ref, title, rest of the title, when, body).
# Lane 0 is the full-time line. Lane 1 is a branch that runs beside it from its row up to today.
ABOUT = [
    (0, "HEAD -> main", "Senior Flutter Developer", " @ AZM Squad", "Apr 2026 - now",
     "Saudi government and enterprise apps: permits on ArcGIS maps, contract e-signing, housing finance"),
    (0, "tag: certified", "Claude Certified Developer", " - Foundations, Anthropic", "Dec 2026", ""),
    (0, "", "Senior Flutter Developer", " @ IX-Solution", "Jun 2022 - Apr 2026",
     "Veterinary and healthcare platforms, ZATCA-compliant POS and ERP, government vehicle tracking"),
    (0, "", "1st place", " IbTIECar Metaverse Marathon, 4th of 292 at Dell Envision the Future", "2022", ""),
    (0, "", "Flutter Squad Mentor", " @ CIS Team MU, mentored 50+ students", "2021 - 2022", ""),
    (1, "freelance", "Remote contracts", " for clients in 4 countries", "Mar 2021 - now",
     "Saudi Arabia, Germany, Oman and Egypt: IoT, women's health, e-learning, e-commerce and food tech"),
    (0, "", "Flutter Developer", " @ Delta Soft", "Sep 2020 - Apr 2021", ""),
    (0, "", "init:", " BSc in Computer Science, Mansoura University", "2018 - 2022",
     "Graduation project GHug (A+): AI and IoT baby-cry translation with a smartwatch"),
]
# Skills by group, the main ones first: every row fades from its first chip to its last
STACK = [
    ("Mobile", ["Flutter", "Dart", "Android", "iOS", "Flutter Web", "RTL localization"]),
    ("Arch", ["Clean Architecture", "Modular", "White-label", "MVVM", "SOLID"]),
    ("State", ["BLoC", "Cubit", "Provider", "Riverpod", "GetX"]),
    ("APIs", ["REST", "Socket.IO", "MQTT", "BLE", "Google Maps", "ArcGIS", "Agora"]),
    ("Data", ["Firebase", "Node.js", "Python", "MySQL", "MongoDB", "SQLite", "ObjectBox"]),
    ("Delivery", ["Testing", "CI/CD", "GitHub Actions", "Shorebird", "FVM", "Flavors"]),
    ("AI", ["Claude Code", "Claude API", "MCP", "Spec Kit"]),
    ("Web", ["React", "TypeScript", "Vite"]),
]
FEATURED = [
    "FlutterRoadmap",
    "Flutter_CI-CD_Pipeline",
    "magic_dropdown_search",
    "country_info_picker",
    "search_map",
    "select_range_date",
]
# Flutter packages published on pub.dev. GitHub reports some of them as C++ because of the generated desktop runners.
PACKAGES = ["magic_dropdown_search", "country_info_picker", "search_map", "select_range_date"]
# Card text of a featured repo. A repo that is not listed here shows its description from GitHub.
DESCRIPTIONS = {
    "FlutterRoadmap": "A roadmap and guide for beginners who are starting with Flutter.",
    "Flutter_CI-CD_Pipeline": "GitHub Actions template that builds the APK and shares it to Drive, Telegram and email.",
    "country_info_picker": "Country picker for Flutter with flag, dial code, nationality and the maximum phone number length.",
    "search_map": "Google Maps Places search field for Flutter with autocomplete and place details.",
    "select_range_date": "Date range picker for Flutter with a customizable look and easy access to the selected dates.",
}
LINKS = [("linkedin", "LinkedIn"), ("email", "Email")]  # (icon in ICONS, label); the README holds the addresses
# Must match "Display code time publicly" range on wakatime.com/settings/profile
WAKA_RANGE = os.environ.get("TIME_RANGE", "all_time")
OUT = os.environ.get("OUT_DIR", "assets/generated")
AVATAR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "avatar.txt")
AVATAR_CELLS = 36
AVATAR_CROP = (0.207, 0.011, 0.859, 0.663)  # left, top, right, bottom of the picture, as fractions

# "ramp" is the contribution scale, from an empty square to the busiest one.
THEMES = {
    "dark": {
        "bg": "#0d1117", "border": "#30363d", "chip": "#161b22", "text": "#e6edf3", "muted": "#9198a1", "faint": "#7d8590",
        "accent": "#54c5f8", "dim": "#2f9fe0", "ramp": ["#161b22", "#0c3a5c", "#0f5f99", "#1f93d6", "#54c5f8"], "invert": False,
    },
    "light": {
        "bg": "#ffffff", "border": "#d0d7de", "chip": "#f6f8fa", "text": "#1f2328", "muted": "#59636e", "faint": "#6e7781",
        "accent": "#0553b1", "dim": "#0969da", "ramp": ["#ebedf0", "#bfe3fb", "#6cc0f5", "#1c8fe0", "#0553b1"], "invert": True,
    },
}
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"
CH = 0.6  # width of one monospace character in em; textLength fits every text to it on any font
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# 5x7 letters for the name in the hero card
FONT = {
    "A": ".XXX. X...X X...X XXXXX X...X X...X X...X", "B": "XXXX. X...X X...X XXXX. X...X X...X XXXX.",
    "C": ".XXXX X.... X.... X.... X.... X.... .XXXX", "D": "XXXX. X...X X...X X...X X...X X...X XXXX.",
    "E": "XXXXX X.... X.... XXXX. X.... X.... XXXXX", "F": "XXXXX X.... X.... XXXX. X.... X.... X....",
    "G": ".XXXX X.... X.... X.XXX X...X X...X .XXX.", "H": "X...X X...X X...X XXXXX X...X X...X X...X",
    "I": "XXXXX ..X.. ..X.. ..X.. ..X.. ..X.. XXXXX", "J": "..XXX ...X. ...X. ...X. ...X. X..X. .XX..",
    "K": "X...X X..X. X.X.. XX... X.X.. X..X. X...X", "L": "X.... X.... X.... X.... X.... X.... XXXXX",
    "M": "X...X XX.XX X.X.X X.X.X X...X X...X X...X", "N": "X...X XX..X X.X.X X..XX X...X X...X X...X",
    "O": ".XXX. X...X X...X X...X X...X X...X .XXX.", "P": "XXXX. X...X X...X XXXX. X.... X.... X....",
    "Q": ".XXX. X...X X...X X...X X.X.X X..X. .XX.X", "R": "XXXX. X...X X...X XXXX. X.X.. X..X. X...X",
    "S": ".XXXX X.... X.... .XXX. ....X ....X XXXX.", "T": "XXXXX ..X.. ..X.. ..X.. ..X.. ..X.. ..X..",
    "U": "X...X X...X X...X X...X X...X X...X .XXX.", "V": "X...X X...X X...X X...X X...X .X.X. ..X..",
    "W": "X...X X...X X...X X.X.X X.X.X XX.XX X...X", "X": "X...X X...X .X.X. ..X.. .X.X. X...X X...X",
    "Y": "X...X X...X .X.X. ..X.. ..X.. ..X.. ..X..", "Z": "XXXXX ....X ...X. ..X.. .X... X.... XXXXX",
}
# 7x7 icons for the link chips
ICONS = {
    "linkedin": "X...... ....... X.XXX.. X.X..X. X.X..X. X.X..X. X.X..X.",
    "email": "....... XXXXXXX XX...XX X.X.X.X X..X..X XXXXXXX .......",
    "twitter": "X.....X .X...X. ..X.X.. ...X... ..X.X.. .X...X. X.....X",
}


def num(v, digits=1):
    """Shortest text for a coordinate: 12.0 -> 12, 12.50 -> 12.5."""
    if isinstance(v, int):
        return str(v)
    return f"{round(v, digits) + 0.0:.{digits}f}".rstrip("0").rstrip(".")


def fit(size, room, chars):
    """Largest whole font size, up to `size`, at which `chars` characters fit into `room` pixels."""
    return max(8, min(size, int(room / (CH * max(chars, 1)))))


def count(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


class Group:
    def __init__(self, card, cls):
        self.card, self.cls = card, cls

    def __enter__(self):
        self.outer, self.card.out = self.card.out, []

    def __exit__(self, *exc):
        inner, self.card.out = self.card.out, self.outer
        self.card.out.append(f'<g class="{self.cls}">{"".join(inner)}</g>')


class Card:
    """One SVG card. at() returns a class that fades an element in at a given second. Everything
    fades out together shortly before the period ends, then the build starts again."""

    def __init__(self, theme, w, h, period, label, rx=12):
        self.th, self.w, self.h, self.T, self.label, self.rx = THEMES[theme], w, h, period, label, rx
        self.clear = period - 1.7  # second at which the card starts to clear
        self.frames = {}  # timing -> (class name, css)
        self.out = []

    def pct(self, seconds):
        return num(min(99.9, max(0.0, seconds / self.T * 100)), 2)

    def rule(self, key, prefix, keyframes, extra=""):
        if key not in self.frames:
            name = f"{prefix}{len(self.frames)}"
            self.frames[key] = (name, f"@keyframes {name}{{{keyframes}}}.{name}{{animation:{name} {self.T}s linear infinite{extra}}}")
        return self.frames[key][0]

    def at(self, t, gone=None, fade=0.25):
        """Class for an element that shows from second `t` until `gone` (default: until the card clears)."""
        t, gone = max(0.0, round(t, 2)), round(self.clear if gone is None else gone, 2)
        return self.rule((t, gone, fade), "k", (
            f"0%,{self.pct(t)}%{{opacity:0}}{self.pct(t + fade)}%,{self.pct(gone)}%{{opacity:1}}"
            f"{self.pct(gone + 0.45)}%,100%{{opacity:0}}"))

    def group(self, cls):
        return Group(self, cls)

    def text(self, x, y, spans, cls="", size=18, anchor="", t=None, gone=None, fade=0.25):
        """spans is a string or a list of (string, classes). Returns the text width."""
        if isinstance(spans, str):
            spans = [(spans, "")]
        width = sum(len(s) for s, _ in spans) * CH * size
        body = "".join(f'<tspan class="{k}">{escape(s)}</tspan>' if k else escape(s) for s, k in spans)
        if t is not None:
            cls = f"{cls} {self.at(t, gone, fade)}".strip()
        attrs = (f' text-anchor="{anchor}"' if anchor else "") + (f' class="{cls}"' if cls else "")
        self.out.append(f'<text x="{num(x)}" y="{num(y)}" font-size="{size}" textLength="{num(width)}"{attrs}>{body}</text>')
        return width

    def typed(self, x, y, spans, cls="", size=18, t=0.0, dur=0.8, cursor=True):
        """Text revealed one character at a time: a background-coloured cover shrinks away from it."""
        w = self.text(x, y, spans, cls, size, t=t - 0.05, fade=0.02)
        chars, bg, accent = round(w / (CH * size)), self.th["bg"], self.th["accent"]
        a, b = self.pct(t), self.pct(t + dur)
        cover = self.rule(("cover", len(self.frames)), "c", (
            f"0%,{a}%{{transform:scaleX(1);animation-timing-function:steps({chars},end)}}"
            f"{b}%,{self.pct(self.clear + 0.45)}%{{transform:scaleX(0)}}{self.pct(self.clear + 0.5)}%,100%{{transform:scaleX(1)}}"))
        self.out.append(
            f'<g transform="translate({num(x + w + 3)},{num(y)})"><rect class="cv {cover}" x="{num(-w - 6)}" y="{num(-size)}" '
            f'width="{num(w + 6)}" height="{num(size * 1.4)}" fill="{bg}"/></g>')
        if cursor:
            move = self.rule(("cursor", len(self.frames)), "u", (
                f"0%,{a}%{{transform:translateX({num(-w)}px);animation-timing-function:steps({chars},end)}}"
                f"{b}%,100%{{transform:translateX(0)}}"), ",bl 1.1s steps(1) infinite")
            self.out.append(
                f'<g class="{self.at(t - 0.4)}" transform="translate({num(x + w + 5)},{num(y)})"><rect class="{move}" '
                f'y="{num(-size * 0.82)}" width="{num(size * 0.5)}" height="{num(size)}" fill="{accent}"/></g>')
        return w

    def squares(self, cells, size, r=None):
        """Rounded squares, one <path> per (classes, level). cells: (x, y, level, classes)."""
        r = round(size * 0.2, 1) if r is None else r
        side, groups = num(size - 2 * r), {}
        for x, y, level, cls in cells:
            groups.setdefault((cls, level), []).append(f"M{num(x + r)} {num(y + r)}h{side}v{side}h-{side}z")
        for (cls, level), d in groups.items():
            self.out.append(f'<path class="{f"l{level} {cls}".strip()}" stroke-width="{num(2 * r)}" d="{"".join(d)}"/>')

    def header(self, title, note="", output="", x=40, y=46, cursor=True):
        """Title line of a card: a square, the title, the command that "printed" the card and its output."""
        self.squares([(x, y - 13, 4, "")], 14)
        end = x + 24 + self.text(x + 24, y, title, "ft w", 20)
        if note:
            end += 14 + self.text(end + 14, y, note, "fm", 17)
        if output:
            end += 12 + self.text(end + 12, y, output, "ft w", 17)
        if cursor:
            accent = self.th["accent"]
            self.out.append(f'<rect class="bl" x="{num(end + 8)}" y="{y - 14}" width="9" height="17" fill="{accent}"/>')

    def svg(self):
        th, w, h = self.th, self.w, self.h
        css = (
            f"path{{stroke-linejoin:round}}text{{fill:{th['text']}}}"
            + "".join(f".l{i}{{fill:{c};stroke:{c}}}" for i, c in enumerate(th["ramp"]))
            + f".lo{{fill:{th['faint']};stroke:{th['faint']}}}"
            + f".ft{{fill:{th['text']}}}.fm{{fill:{th['muted']}}}.ff{{fill:{th['faint']}}}.fa{{fill:{th['accent']}}}.fd{{fill:{th['dim']}}}"
            + ".w{font-weight:700}.n{opacity:0}.cv{transform:scaleX(0)}"
            + "@keyframes bl{50%{opacity:0}}.bl{animation:bl 1.1s steps(1) infinite}"
            + "".join(rule for _, rule in self.frames.values())
            + "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'aria-label={quoteattr(self.label)} font-family="{MONO}">\n<style>{css}</style>\n'
            f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="{self.rx}" fill="{th["bg"]}" stroke="{th["border"]}"/>\n'
            + "\n".join(self.out) + "\n</svg>\n"
        )


# -------------------------------------------------------------------- cards


def avatar_grid():
    with open(AVATAR, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def hero_svg(theme):
    """Portrait and first name out of squares: scattered squares settle into the picture and the letters."""
    th, rnd = THEMES[theme], random.Random(11)
    grid = avatar_grid()
    n, pitch, cell, x0, y0 = len(grid), 8, 6.8, 40, 40
    side = n * pitch
    c = Card(theme, 1200, 2 * y0 + side, 30, f"{NAME} - {', '.join(ROLES)}. {TAGLINE}. {LOCATION}.")

    c.squares([(x0 + x * pitch, y0 + y * pitch, 0, "") for y in range(n) for x in range(n)], cell)
    figure = [(x, y, int(v)) for y, row in enumerate(grid) for x, v in enumerate(row) if v != "."]
    empty = [(x, y) for y, row in enumerate(grid) for x, v in enumerate(row) if v == "."]
    cells = []
    for x, y in rnd.sample(empty, len(empty) // 7):  # stray squares that flicker before the portrait settles
        cls = "n " + c.at(rnd.choice((0.1, 0.4, 0.7)), rnd.choice((1.5, 2.0, 2.5)), 0.2)
        cells.append((x0 + x * pitch, y0 + y * pitch, rnd.choice((1, 1, 2)), cls))
    rnd.shuffle(figure)
    steps = 28
    for i, (x, y, v) in enumerate(figure):
        k = i * steps // len(figure)
        level = max(1, 4 - v if th["invert"] else v)
        cells.append((x0 + x * pitch, y0 + y * pitch, level, c.at(0.2 + k * 0.1, c.clear + k * 0.02)))
    c.squares(cells, cell)

    word = "".join(ch for ch in NAME.split()[0].upper() if ch in FONT)
    cols, rows, gx = 6 * len(word) + 3, 9, x0 + side + 44
    p = min(24, (1160 - gx + 4) // cols)
    s = p - 4
    lit = {(2 + 6 * i + cx, 1 + r) for i, ch in enumerate(word) for r, line in enumerate(FONT[ch].split())
           for cx, v in enumerate(line) if v == "X"}
    c.squares([(gx + x * p, y0 + y * p, 0, "") for y in range(rows) for x in range(cols)], s)
    cells = []
    for y in range(rows):  # a noisy contribution graph first...
        for x in range(cols):
            if rnd.random() < 0.45:
                off = 1.4 + round(1.7 * x / cols / 0.2) * 0.2 + rnd.choice((0, 0.2, 0.4))
                cls = "n " + c.at(rnd.choice((0.15, 0.45, 0.75)), off, 0.2)
                cells.append((gx + x * p, y0 + y * p, rnd.choice((1, 1, 2, 2, 3)), cls))
    for x, y in sorted(lit):  # ...then the name lights up from left to right
        t = 1.6 + round(1.7 * x / cols, 1) + rnd.choice((0, 0.1, 0.2))
        cells.append((gx + x * p, y0 + y * p, 4, c.at(t, c.clear + round(0.5 * x / cols, 1))))
    c.squares(cells, s)

    ty = y0 + rows * p + 34
    title = [(NAME, "ft w"), (" · " + " · ".join(ROLES), "fm")]
    c.typed(gx, ty, title, size=fit(20, 1160 - gx, sum(len(part) for part, _ in title)), t=3.6, dur=1.0)
    place = 1160 - len(LOCATION) * CH * 16 - 20  # left edge of the square in front of the location
    c.text(gx, ty + 28, TAGLINE, "fm", fit(17, place - 24 - gx, len(TAGLINE)), t=4.8)
    c.squares([(place, ty + 17, 3, c.at(5.0))], 12)
    c.text(1160, ty + 28, LOCATION, "fm", 16, anchor="end", t=5.0)
    return c.svg()


def about_svg(theme):
    """Career as a commit graph. A lane-1 row opens a second line that stays beside the main one up to the top."""
    th, top, step, lanes, tx = THEMES[theme], 104, 38, (52, 74), 104
    ys, y = [], top
    for row in ABOUT:
        ys.append(y)
        y += step + (24 if row[5] else 0)
    c = Card(theme, 1200, y - 8, 44, "About: " + "; ".join(f"{bold}{rest} ({when})" for _, _, bold, rest, when, _ in ABOUT))
    c.header("about", "git log --graph")
    bg, accent, line = th["bg"], th["accent"], th["ramp"][2]
    side = next((i for i, row in enumerate(ABOUT) if row[0] == 1), None)

    def node(x, y, cls, hollow):
        if hollow:  # an open end: HEAD, or a branch that is still running
            c.out.append(f'<rect class="{cls}" x="{x - 5}" y="{y - 11}" width="10" height="10" rx="2.5" fill="{bg}" stroke="{accent}" stroke-width="2"/>')
        else:
            c.squares([(x - 6, y - 12, 4, cls)], 12)

    def wire(x, y1, y2, cls):
        c.out.append(f'<rect class="{cls}" x="{x - 1}" y="{y1}" width="2" height="{y2 - y1}" fill="{line}"/>')

    def title(row):
        _, ref, bold, rest, _, _ = row
        sha = hashlib.sha1(f"{bold}{rest}".encode()).hexdigest()[:7]
        return [(sha + " ", "fd")] + ([(f"({ref}) ", "fa w")] if ref else []) + [(bold, "ft w"), (rest, "ft")]

    # One size for the titles and one for the bodies, small enough for the longest row to stay clear of its date
    size = min(fit(18, 1160 - tx - len(row[4]) * CH * 14 - 24, sum(len(part) for part, _ in title(row))) for row in ABOUT)
    indent = tx + 8 * CH * size
    small = min([fit(16, 1160 - indent, len(row[5])) for row in ABOUT if row[5]] or [16])

    last = None  # previous row on the main lane
    for i, row in enumerate(ABOUT):
        lane, when, body = row[0], row[4], row[5]
        y, t = ys[i], 0.5 + i * 0.4
        early = c.at(t - 0.15)
        if lane == 0:
            if last is not None:
                wire(lanes[0], ys[last] + 3, y - 15, early)
            if side is not None and i == side + 1:  # the branch leaves the main line here
                c.out.append(f'<path class="{early}" d="M{lanes[1]} {ys[side] + 3}V{y - 28}L{lanes[0] + 7} {y - 9}" fill="none" stroke="{line}" stroke-width="2"/>')
            node(lanes[0], y, c.at(t), i == 0)
            last = i
        if side is not None and i <= side:
            if i:
                wire(lanes[1], ys[i - 1] + (3 if i - 1 in (0, side) else -15), y - 15, early)
            if i in (0, side):
                node(lanes[1], y, c.at(t), i == 0)
        c.text(tx, y, title(row), size=size, t=t)
        c.text(1160, y, when, "ff", 14, anchor="end", t=t + 0.15)
        if body:
            c.text(indent, y + 24, body, "fm", small, t=t + 0.2)
    return c.svg()


def stack_svg(theme):
    th, top, step = THEMES[theme], 80, 46
    total = sum(len(items) for _, items in STACK)
    c = Card(theme, 1200, top + len(STACK) * step + 10, 40,
             "Tech stack: " + "; ".join(f"{g}: {', '.join(i)}" for g, i in STACK))
    c.header("stack", "ls ~/stack | wc -l", str(total))
    chip, border, idx = th["chip"], th["border"], 0
    for r, (group, items) in enumerate(STACK):
        y = top + r * step
        c.text(40, y + 23, group.lower() + "/", "fm", 16)
        x = 164
        for j, item in enumerate(items):
            w = 38 + len(item) * CH * 17 + 14
            level = 4 - round(2 * j / max(1, len(items) - 1))  # a row fades from its first skill to its last
            with c.group(c.at(0.4 + idx * 0.07)):
                c.out.append(f'<rect x="{num(x)}" y="{y}" width="{num(w)}" height="34" rx="8" fill="{chip}" stroke="{border}"/>')
                c.squares([(x + 14, y + 11, level, "")], 12)
                c.text(x + 38, y + 23, item, "ft", 17)
            x += w + 10
            idx += 1
    return c.svg()


def stats_svg(theme, tiles, langs, repo_count):
    """tiles: (value, text shown, label), one bar each. langs: (name, share of the repos), largest first."""
    th, base, p, s = THEMES[theme], 262, 18, 14.5
    c = Card(theme, 1200, 316, 28, "Stats: " + ", ".join(f"{shown} {label}" for _, shown, label in tiles)
             + ". Languages: " + ", ".join(f"{name} {share * 100:.0f}%" for name, share in langs))
    c.header("stats", f"gh api users/{USER}")
    slot = 690 / len(tiles)
    for j, (value, shown, label) in enumerate(tiles):  # bar height is logarithmic: the values are too far apart
        cx, t = 40 + slot * (j + 0.5), 0.5 + j * 0.25
        rows = max(1, min(9, round(2.2 * math.log10(max(value, 1)))))
        cells = []
        for k in range(rows):
            level = 1 + round(3 * k / (rows - 1)) if rows > 1 else 4
            cells += [(cx - 25.2 + q * p, base - (k + 1) * p, level, c.at(t + k * 0.07)) for q in range(3)]
        c.squares(cells, s)
        c.text(cx, base - rows * p - 10, shown, "ft w", 18, anchor="middle", t=t + rows * 0.07)
        c.text(cx, base + 20, label, "fm", 13, anchor="middle")

    border = th["border"]
    c.out.append(f'<rect x="752" y="72" width="1" height="216" fill="{border}"/>')
    c.header("languages", f"{repo_count} public repos", x=776, cursor=False)
    gx, gy = 776, 84
    exact = [share * 100 for _, share in langs]
    counts = [int(v) for v in exact]
    for i in sorted(range(len(exact)), key=lambda i: counts[i] - exact[i])[: 100 - sum(counts)]:
        counts[i] += 1  # largest remainders get the squares that rounding left over
    cells, idx = [], 0
    for rank, ((name, share), count) in enumerate(zip(langs, counts)):
        level, start = (4 - rank if rank < 4 else "o"), round(0.8 + idx * 0.022, 1)
        for _ in range(count):
            cells.append((gx + idx % 10 * p, gy + idx // 10 * p, level, c.at(round(0.8 + idx * 0.022, 1))))
            idx += 1
        y = gy + 13 + rank * 30
        with c.group(c.at(start)):
            c.squares([(gx + 208, y - 11, level, "")], 12)
            c.text(gx + 228, y, name, "ft", 15)
            c.text(1160, y, f"{share * 100:.0f}%", "fm", 14, anchor="end")
    c.squares(cells, s)
    return c.svg()


def activity_svg(theme, a):
    """Every week since the account was created: one row per year, one square per week."""
    years, p, s, x0, y0 = a["years"], 20, 15.6, 96, 108
    bottom = y0 + len(years) * p
    c = Card(theme, 1200, bottom + 92, 34, f"{a['total']:,} contributions since {years[0]}, "
             f"{a['last_year']:,} in the last 12 months, longest streak {a['streak']} days")
    c.header("contributions", f"every week since {years[0]}")
    for m, name in enumerate(MONTHS):
        c.text(x0 + (date(2023, m + 1, 1).timetuple().tm_yday - 1) // 7 * p, y0 - 10, name, "ff", 13)
    c.squares([(x0 + col * p, y0 + r * p, 0, "") for r in range(len(years)) for col in range(53)], s)
    cells, steps = [], 42
    for r, year in enumerate(years):
        c.text(40, y0 + r * p + 12, str(year), "ff", 13)
        for col in range(53):
            level = a["levels"].get((year, col), 0)
            if level:
                k = (r * 53 + col) * steps // (len(years) * 53)
                cells.append((x0 + col * p, y0 + r * p, level, c.at(0.5 + k * 0.1, c.clear + k * 0.015)))
    c.squares(cells, s)
    figures = [
        (f"{a['total']:,}", f"contributions since {years[0]}"),
        (f"{a['last_year']:,}", "in the last 12 months"),
        (f"{a['streak']} days", "longest streak"),
        (f"{a['best_total']:,}", f"best year, {a['best_year']}"),
    ]
    for i, (value, caption) in enumerate(figures):
        with c.group(c.at(5.0 + i * 0.2)):
            c.text(40 + i * 280, bottom + 40, value, "fa w", 26)
            c.text(40 + i * 280, bottom + 63, caption, "fm", 14)
    return c.svg()


def projects_svg(theme):
    c = Card(theme, 1200, 72, 20, "Featured open source")
    c.header("projects", f"gh repo list {USER} --limit {len(FEATURED)}", y=43)
    return c.svg()


def wrap(text, width, max_lines):
    lines, cur = [], ""
    for word in text.split():
        if len(cur) + len(word) + 1 > width and cur:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: width - 1].rstrip() + "…"
    return lines


def project_svg(theme, repo, index):
    th, w, h, t0 = THEMES[theme], 590, 196, index * 0.3
    name = repo["name"]
    desc = "".join(ch for ch in DESCRIPTIONS.get(name) or repo.get("description") or "" if ord(ch) < 0x2000)
    desc = desc.strip().rstrip('"').strip() or "Open-source project"
    lang = "Dart" if name in PACKAGES else repo.get("language") or "Docs"
    badge = "pub.dev" if name in PACKAGES else "public"
    c = Card(theme, w, h, 36, f"{name}: {desc}")
    c.squares([(28, 31, 4, "")], 14)
    c.typed(52, 44, name, "fa w", 19, t=t0 + 0.3, dur=0.5, cursor=False)
    border = th["border"]
    bw = len(badge) * CH * 12 + 22
    c.out.append(f'<rect x="{num(w - 28 - bw)}" y="27" width="{num(bw)}" height="24" rx="12" fill="none" stroke="{border}"/>')
    c.text(w - 28 - bw / 2, 43.5, badge, "fm", 12, anchor="middle")
    for i, line in enumerate(wrap(desc, 54, 2)):
        c.text(28, 84 + i * 25, line, "ft", 16, t=t0 + 0.9 + i * 0.15)
    y = h - 30
    stars, forks = repo.get("stargazers_count", 0), repo.get("forks_count", 0)
    right = " · ".join(count(n, word) for n, word in ((stars, "star"), (forks, "fork")) if n)
    limit = w - 28 - len(right) * CH * 14 - 18
    with c.group(c.at(t0 + 1.3)):
        c.squares([(28, y - 11, 3, "")], 12)
        x = 48 + c.text(48, y, lang, "fm", 14) + 14
        for topic in [tp for tp in repo.get("topics") or [] if tp.lower() != lang.lower()][:3]:
            if x + len(topic) * CH * 14 > limit:
                break
            x += c.text(x, y, topic, "ff", 14) + 14
        if right:
            c.text(w - 28, y, right, "fm", 14, anchor="end")
    return c.svg()


def link_svg(theme, key, label):
    rnd, p = random.Random(key), 4
    c = Card(theme, round(58 + len(label) * CH * 18 + 20), 56, 16, label, rx=10)
    rows = ICONS[key].split()
    c.squares([(16 + x * p, 14 + y * p, 0, "") for y in range(7) for x in range(7)], 3.2)
    lit = [(x, y) for y, row in enumerate(rows) for x, v in enumerate(row) if v == "X"]
    rnd.shuffle(lit)
    c.squares([(16 + x * p, 14 + y * p, 4, c.at(0.2 + i * 10 // len(lit) * 0.1)) for i, (x, y) in enumerate(lit)], 3.2)
    c.text(58, 34.5, label, "ft w", 18)
    return c.svg()


def footer_svg(theme):
    c = Card(theme, 1200, 116, 18, "git push origin main: everything up-to-date")
    c.text(40, 46, "$", "fa w", 18)
    c.typed(62, 46, "git push origin main", "ft", 18, t=0.4, dur=1.0)
    count, p = 44, 16
    c.squares([(40 + i * p, 68, 0, "") for i in range(count)], 12)
    c.squares([(40 + i * p, 68, 1 + i * 4 // count, c.at(round(1.7 + i * 0.04, 1))) for i in range(count)], 12)
    c.text(40 + count * p + 10, 79, "100%", "fm", 15, t=3.5)
    c.text(1160, 79, "Everything up-to-date", "fa w", 16, anchor="end", t=3.8)
    return c.svg()


# ---------------------------------------------------------------- live data


def get_json(url, headers, payload=None):
    req = urllib.request.Request(
        url, data=None if payload is None else json.dumps(payload).encode(),
        headers={"User-Agent": f"{USER}-profile-readme/1.0", "Accept": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.load(resp)
        if resp.status == 202:
            raise TimeoutError("still being calculated (202)")
        return body


def retry(fn, what):
    """Returns fn() or None after 3 temporary failures. Config errors (4xx) abort the run."""
    err = ""
    for attempt in range(3):
        try:
            return fn()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            err = f"{what} error {e.code} {e.reason}: {detail}"
            if e.code < 500 and e.code not in (403, 429) or (e.code == 403 and "wakatime" in what.lower()):
                sys.exit(err)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as e:
            err = f"{what} request failed: {e}"
        print(f"Attempt {attempt + 1} failed: {err}")
        time.sleep(20)
    print(f"::warning::{err} - keeping the existing card, will retry on next schedule")
    return None


def fetch_waka():
    data = retry(lambda: get_json(f"https://wakatime.com/api/v1/users/{USER}/stats/{WAKA_RANGE}", {})["data"], "WakaTime")
    if data is not None and not data.get("languages"):
        if data.get("is_up_to_date") is False:
            print("::warning::WakaTime stats are still updating - keeping the existing card")
            return None
        sys.exit("WakaTime returned no languages. Turn on 'Display languages publicly' at https://wakatime.com/settings/profile")
    return data


def auth():
    token = os.environ.get("GH_TOKEN", "")
    return {"Authorization": f"Bearer {token}"} if token else {}


def fetch_github():
    def load():
        user = get_json(f"https://api.github.com/users/{USER}", auth())
        repos, page = [], 1
        while True:
            chunk = get_json(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner&page={page}", auth())
            repos += chunk
            if len(chunk) < 100:
                break
            page += 1
        return {"user": user, "repos": [r for r in repos if not r.get("private")]}

    return retry(load, "GitHub API")


CALENDAR = (
    "query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){contributionsCollection(from:$from,to:$to){"
    "contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"
)


def fetch_contributions(github):
    """One contribution calendar per year since the account was created. The GraphQL API needs a token."""
    if not github or not auth():
        print("::warning::No GitHub data or GH_TOKEN - keeping the existing activity cards")
        return None

    def load():
        years = {}
        for year in range(int(github["user"]["created_at"][:4]), datetime.now(timezone.utc).year + 1):
            body = get_json("https://api.github.com/graphql", auth(), {"query": CALENDAR, "variables": {
                "login": USER, "from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"}})
            if body.get("errors"):
                raise ValueError(body["errors"][0].get("message", "GraphQL error"))
            years[year] = body["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        return years

    return retry(load, "GitHub GraphQL")


def summarize(calendars):
    """Yearly calendars -> totals, longest streak and a level (1-4) for every (year, week) with activity."""
    today = datetime.now(timezone.utc).date()
    days = {}
    for year, calendar in calendars.items():
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                when = date.fromisoformat(day["date"])
                if when.year == year and when <= today:
                    days[when] = day["contributionCount"]
    weeks, streak, run, prev = {}, 0, 0, None
    for when in sorted(days):
        if days[when]:
            key = (when.year, (when.timetuple().tm_yday - 1) // 7)
            weeks[key] = weeks.get(key, 0) + days[when]
            run = run + 1 if run and (when - prev).days == 1 else 1
            streak, prev = max(streak, run), when
        else:
            run = 0
    busy = sorted(weeks.values())
    cuts = [busy[min(len(busy) - 1, int(f * len(busy)))] for f in (0.35, 0.65, 0.88)] if busy else []
    totals = {year: calendar["totalContributions"] for year, calendar in calendars.items()}
    best = max(totals, key=totals.get)
    return {
        "years": sorted(calendars),
        "levels": {key: 1 + sum(v > cut for cut in cuts) for key, v in weeks.items()},
        "total": sum(totals.values()),
        "last_year": sum(v for when, v in days.items() if when > today - timedelta(days=365)),
        "streak": streak,
        "best_year": best,
        "best_total": totals[best],
    }


def hours(waka):
    secs = waka.get("total_seconds_including_other_language") or waka.get("total_seconds")
    if secs:
        return int(secs // 3600)
    text = waka.get("human_readable_total_including_other_language") or waka.get("human_readable_total") or ""
    digits = text.split(" hrs")[0].replace(",", "") if " hrs" in text else ""
    return int(digits) if digits.isdigit() else None


def languages(own, top=4):
    """Share of the public repos by primary language, the largest `top` plus Other."""
    counts = {}
    for repo in own:
        lang = "Dart" if repo["name"] in PACKAGES else repo.get("language")
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    total = sum(counts.values()) or 1
    langs = [(name, n / total) for name, n in ranked[:top]]
    rest = sum(n for _, n in ranked[top:])
    return (langs + [("Other", rest / total)] if rest else langs), total


def build(waka, github, calendars, out=OUT):
    """Returns the written file names. Live cards are skipped when their data is None."""
    files = {}

    def add(name, draw, *args):
        for theme in THEMES:
            files[f"{name}-{theme}.svg"] = draw(theme, *args)

    add("hero", hero_svg)
    add("about", about_svg)
    add("stack", stack_svg)
    add("projects", projects_svg)
    add("footer", footer_svg)
    for key, label in LINKS:
        add(f"link-{key}", link_svg, key, label)
    activity = summarize(calendars) if calendars else None
    if activity:
        add("activity", activity_svg, activity)
    if github:
        repos = github["repos"]
        own = [r for r in repos if not r.get("fork")]
        by_name = {r["name"]: r for r in repos}
        for index, name in enumerate(FEATURED):
            if name in by_name:
                add(f"project-{name}", project_svg, by_name[name], index)
        coded = hours(waka) if waka else None
        if activity and coded:
            followers = (github.get("user") or {}).get("followers") or 0
            tiles = [
                (activity["total"], "", "contributions"),
                (coded, f"{coded:,}+", "hours coded"),
                (sum(r.get("stargazers_count", 0) for r in own), "", "stars earned"),
                (followers, "", "followers"),
                (len(repos), "", "public repos"),
                (sum(r.get("forks_count", 0) for r in own), "", "forks"),
            ]
            tiles = sorted(((v, shown or f"{v:,}", label) for v, shown, label in tiles), key=lambda tile: -tile[0])
            langs, counted = languages(own)
            add("stats", stats_svg, tiles, langs, counted)
    os.makedirs(out, exist_ok=True)
    for name, svg in files.items():
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(svg)
    live = ["activity", "stats"] + [f"project-{name}" for name in FEATURED]  # may have been skipped: keep what is there
    keep = set(files) | {f"{name}-{theme}.svg" for name in live for theme in THEMES}
    for name in os.listdir(out):
        if name.endswith(".svg") and name not in keep:
            os.remove(os.path.join(out, name))  # a card that is no longer part of the profile
    return sorted(files)


def pixelate(path):
    """Redraw avatar.txt from a picture: '.' is background, 0-4 is brightness. Needs Pillow.
    Background means dark and not warm-toned, which suits a figure in front of a dark, cool backdrop."""
    import colorsys

    from PIL import Image, ImageFilter

    img = Image.open(path).convert("RGB")
    box = tuple(round(f * img.size[i % 2]) for i, f in enumerate(AVATAR_CROP))
    n = AVATAR_CELLS
    big = img.crop(box).resize((n * 6, n * 6), Image.LANCZOS)
    plain = big.resize((n, n), Image.BOX).load()
    sharp = big.filter(ImageFilter.UnsharpMask(radius=5, percent=140, threshold=2)).resize((n, n), Image.BOX).load()

    def luma(px):
        return (0.299 * px[0] + 0.587 * px[1] + 0.114 * px[2]) / 255

    rows = []
    for y in range(n):
        row = ""
        for x in range(n):
            hue, sat, _ = colorsys.rgb_to_hsv(*(v / 255 for v in plain[x, y]))
            warm = (hue < 70 / 360 or hue > 330 / 360) and sat > 0.28
            if not warm and luma(plain[x, y]) < 0.42:
                row += "."
            else:
                row += str(sum(luma(sharp[x, y]) ** 1.9 >= cut for cut in (0.05, 0.18, 0.36, 0.60)))
        rows.append(row)
    with open(AVATAR, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")
    print(f"Wrote {AVATAR}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--avatar"]:
        pixelate(sys.argv[2])
    else:
        github = fetch_github()
        print("Wrote:", ", ".join(build(fetch_waka(), github, fetch_contributions(github))))
