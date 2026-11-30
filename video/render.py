"""Render the CarbonVerify showcase video (1920x1080, 30 fps, H.264 + AAC).

    python video/render.py            # full render -> deliverables/CarbonVerify_Showcase.mp4 (+ .srt, poster)
    python video/render.py --stills   # one still per scene -> video/stills/ (fast review)

Every frame is composed with Pillow from 4K app captures (video/capture.py) and piped to ffmpeg.
Captions carry two levels: a plain-English headline and a technical subline.
"""
import argparse
import json
import math
import subprocess
import sys
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "video" / "assets"
OUT = ROOT / "deliverables"
W, H, FPS, XF = 1920, 1080, 30, 0.45          # frame size, frame rate, crossfade seconds
TEAM = ""                                      # e.g. "Team: A. Name · B. Name" - shown on the closing card

# ------------------------------------------------------------------ look
GREEN, GREEN_SOFT, GOLD = (63, 174, 116), (95, 208, 143), (214, 174, 104)
WHITE, MUTED, DIM = (242, 246, 242), (178, 194, 184), (120, 140, 128)
FONT_FILES = {"bold": "segoeuib.ttf", "semi": "seguisb.ttf", "reg": "segoeui.ttf", "light": "segoeuil.ttf",
              "black": "seguibl.ttf"}
MANIFEST = json.loads((ASSETS / "manifest.json").read_text())


@lru_cache(None)
def font(kind, size):
    return ImageFont.truetype(f"C:/Windows/Fonts/{FONT_FILES[kind]}", size)


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def smooth(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def appear(t, start, dur=0.6):
    return ease_out((t - start) / dur)


@lru_cache(None)
def background():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    g = (xx / W * 0.55 + yy / H * 0.45)[..., None]
    base = np.array([7, 20, 14], np.float32) * (1 - g) + np.array([12, 36, 25], np.float32) * g
    glow = np.exp(-(((xx - 1500) / 700) ** 2 + ((yy - 120) / 420) ** 2))[..., None]
    gold = np.exp(-(((xx - 250) / 600) ** 2 + ((yy - 1000) / 380) ** 2))[..., None]
    img = base + glow * np.array([22, 70, 45], np.float32) + gold * np.array([40, 30, 10], np.float32)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for k in range(7):                           # soft soil-layer contour lines
        pts = [(x, 820 + k * 34 + 14 * math.sin(x / 210 + k * 0.9)) for x in range(-20, W + 40, 20)]
        d.line(pts, fill=(160, 210, 175, 12 + k * 2), width=2)
    im.alpha_composite(ov)
    return im


@lru_cache(None)
def logo(size):
    im = Image.open(ASSETS / "logo.png").convert("RGBA")
    return im.resize((size, round(size * im.height / im.width)), Image.LANCZOS)


@lru_cache(None)
def asset(name):
    return Image.open(ASSETS / MANIFEST[name]["file"]).convert("RGB") if name in MANIFEST \
        else Image.open(ASSETS / f"{name}.png").convert("RGB")


# ------------------------------------------------------------------ text helpers
def tracked(d, xy, s, f, fill, spacing=3.0, anchor="center"):
    width = sum(f.getlength(c) for c in s) + spacing * (len(s) - 1)
    x, y = xy
    if anchor == "center":
        x -= width / 2
    for c in s:
        d.text((x, y), c, font=f, fill=fill)
        x += f.getlength(c) + spacing


def rgba(c, a):
    return (*c, int(255 * clamp(a)))


def caption_block(layer, t, beats, y0=916):
    """beats = [(t0, eyebrow, headline, sub)] - the latest started beat is shown."""
    active = [b for b in beats if b[0] <= t]
    if not active:
        return
    t0, eyebrow, head, sub = active[-1]
    nxt = [b[0] for b in beats if b[0] > t]
    a = appear(t, t0, 0.55) * (1 - smooth((t - (nxt[0] - 0.3)) / 0.3) if nxt else 1)
    rise = 14 * (1 - a)
    d = ImageDraw.Draw(layer)
    if eyebrow:
        tracked(d, (W / 2, y0 + rise), eyebrow.upper(), font("semi", 19), rgba(GREEN_SOFT, a), 3.2)
    d.text((W / 2, y0 + 30 + rise), head, font=font("bold", 44), fill=rgba(WHITE, a), anchor="ma")
    if sub:
        d.text((W / 2, y0 + 92 + rise), sub, font=font("reg", 25), fill=rgba(MUTED, a), anchor="ma")


# ------------------------------------------------------------------ app window
WIN_X, WIN_Y, CW, CH, BAR = 224, 30, 1472, 828, 34


@lru_cache(None)
def window_chrome(url):
    """Shadow + rounded frame + browser top bar, as an RGBA layer, and the content mask."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sh).rounded_rectangle((WIN_X, WIN_Y + 16, WIN_X + CW, WIN_Y + BAR + CH + 20), 18, fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(26))
    lay.paste(Image.new("RGBA", (W, H), (0, 0, 0, 255)), (0, 0), sh)
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle((WIN_X, WIN_Y, WIN_X + CW, WIN_Y + BAR + CH), 14, fill=(236, 234, 228, 255))
    for i, c in enumerate([(236, 106, 94), (244, 191, 79), (98, 197, 84)]):
        d.ellipse((WIN_X + 18 + i * 20, WIN_Y + 11, WIN_X + 30 + i * 20, WIN_Y + 23), fill=c)
    pill = (WIN_X + CW / 2 - 260, WIN_Y + 6, WIN_X + CW / 2 + 260, WIN_Y + 28)
    d.rounded_rectangle(pill, 11, fill=(250, 249, 246, 255))
    d.text((WIN_X + CW / 2, WIN_Y + 17), f"carbonverify  \u00b7  {url}", font=font("reg", 14), fill=(110, 112, 106), anchor="mm")
    mask = Image.new("L", (CW, CH), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, -20, CW - 1, CH - 1), 14, fill=255)
    return lay, mask


def fit(name, box, pad=40, aspect=CW / CH):
    """A 16:9 view rect (x, y, w) around a recorded element box."""
    x, y, w, h = MANIFEST[name]["boxes"][box]
    w2, h2 = w + 2 * pad, h + 2 * pad
    vw = max(w2, h2 * aspect)
    return (x + w / 2 - vw / 2, y + h / 2 - vw / aspect / 2, vw)


def full(name, y=0):
    return (0, y, MANIFEST[name]["page_w"])


class Screen:
    def __init__(self, name, dur, kfs, beats, highlights=(), url="/"):
        self.name, self.dur, self.kfs, self.beats, self.hl, self.url = name, dur, kfs, beats, highlights, url
        m = MANIFEST[name]
        self.page_w, self.page_h = m["page_w"], m["page_h"]

    def view(self, t):
        ks = self.kfs
        if t <= ks[0][0]:
            r = ks[0][1]
        elif t >= ks[-1][0]:
            r = ks[-1][1]
        else:
            i = max(j for j in range(len(ks)) if ks[j][0] <= t)
            (ta, ra), (tb, rb) = ks[i], ks[i + 1]
            u = smooth((t - ta) / (tb - ta))
            r = tuple(a + (b - a) * u for a, b in zip(ra, rb))
        x, y, w = r
        w = min(w, self.page_w)
        h = w * CH / CW
        x = clamp(x, 0, self.page_w - w)
        y = clamp(y, 0, max(0, self.page_h - h))
        return x, y, w, h

    def render(self, t):
        frame = background().copy()
        chrome, mask = window_chrome(self.url)
        frame.alpha_composite(chrome)
        im = asset(self.name)
        s = im.width / self.page_w
        x, y, w, h = self.view(t)
        content = im.resize((CW, CH), Image.BILINEAR, box=(x * s, y * s, (x + w) * s, min((y + h) * s, im.height)))
        k = CW / w
        for t0, t1, box in self.hl:
            a = appear(t, t0, 0.5) * (1 - smooth((t - t1) / 0.4))
            if a <= 0.01:
                continue
            bx, by, bw, bh = MANIFEST[self.name]["boxes"][box]
            r = ((bx - x) * k - 10, (by - y) * k - 10, (bx + bw - x) * k + 10, (by + bh - y) * k + 10)
            dim = Image.new("L", (CW, CH), int(150 * a))
            ImageDraw.Draw(dim).rounded_rectangle(r, 14, fill=0)
            content = Image.composite(Image.new("RGB", (CW, CH), (10, 18, 14)), content, dim.filter(ImageFilter.GaussianBlur(3)))
            ov = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
            ImageDraw.Draw(ov).rounded_rectangle(r, 14, outline=rgba(GREEN, a), width=4)
            content = Image.alpha_composite(content.convert("RGBA"), ov).convert("RGB")
        frame.paste(content, (WIN_X, WIN_Y + BAR), mask)
        cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        caption_block(cap, t, self.beats)
        frame.alpha_composite(cap)
        return frame


class Card:
    """A full-frame motion-graphics card drawn by a function f(layer, t)."""

    def __init__(self, dur, f, beats=()):
        self.dur, self.f, self.beats = dur, f, beats

    def render(self, t):
        frame = background().copy()
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        self.f(lay, t, frame)
        caption_block(lay, t, self.beats)
        frame.alpha_composite(lay)
        return frame


# ------------------------------------------------------------------ card drawings
def card_hook(lay, t, frame):
    d = ImageDraw.Draw(lay)
    a1, a2, a3 = appear(t, 0.3, 0.9), appear(t, 2.0, 0.9), appear(t, 3.9, 0.9)
    d.text((W / 2, 380 - 10 * (1 - a1)), "Soil holds more carbon than the atmosphere.", font=font("light", 58), fill=rgba(WHITE, a1), anchor="mm")
    d.text((W / 2, 470 - 10 * (1 - a2)), "Farmers can now earn carbon credits for storing more of it.", font=font("light", 40), fill=rgba(MUTED, a2), anchor="mm")
    d.text((W / 2, 610 - 10 * (1 - a3)), "But how do you prove the carbon is really there?", font=font("bold", 56), fill=rgba(GOLD, a3), anchor="mm")


def card_title(lay, t, frame):
    a, b, c = appear(t, 0.2, 0.8), appear(t, 0.9, 0.8), appear(t, 1.7, 0.8)
    lg = logo(150)
    lg2 = lg.copy()
    lg2.putalpha(lg.getchannel("A").point(lambda v: int(v * a)))
    lay.alpha_composite(lg2, (int(W / 2 - lg.width / 2), int(250 - 20 * (1 - a))))
    d = ImageDraw.Draw(lay)
    d.text((W / 2, 470), "CarbonVerify", font=font("bold", 104), fill=rgba(WHITE, b), anchor="mm")
    d.text((W / 2, 572), "Automated Carbon Credit Verification & Soil Organic Carbon Mapping", font=font("reg", 36), fill=rgba(MUTED, c), anchor="mm")
    tracked(d, (W / 2, 650), "A BIG DATA TECHNOLOGY PROJECT", font("semi", 22), rgba(GREEN_SOFT, c), 4)


def card_problem(lay, t, frame):
    d = ImageDraw.Draw(lay)
    tracked(d, (W / 2, 150), "THE PROBLEM", font("semi", 22), rgba(GREEN_SOFT, appear(t, 0.1)), 4)
    d.text((W / 2, 230), "Verifying soil carbon today is slow, costly and easy to game", font=font("bold", 50),
           fill=rgba(WHITE, appear(t, 0.3)), anchor="mm")
    items = [("01", "Slow and costly", ["Every claim needs lab tests", "on many soil samples."]),
             ("02", "Easy to over-claim", ["Numbers can be inflated and", "samples quietly recycled."]),
             ("03", "Hard to audit", ["Decisions are difficult to", "trace or re-check later."])]
    for i, (num, head, lines) in enumerate(items):
        a = appear(t, 1.0 + i * 0.6, 0.7)
        x0, y0 = 250 + i * 490, 360 + 20 * (1 - a)
        d.rounded_rectangle((x0, y0, x0 + 440, y0 + 330), 22, fill=(255, 255, 255, int(16 * a)), outline=(255, 255, 255, int(40 * a)), width=2)
        d.text((x0 + 40, y0 + 40), num, font=font("black", 64), fill=rgba(GOLD, a))
        d.text((x0 + 40, y0 + 150), head, font=font("bold", 38), fill=rgba(WHITE, a))
        for j, ln in enumerate(lines):
            d.text((x0 + 40, y0 + 215 + j * 38), ln, font=font("reg", 27), fill=rgba(MUTED, a))


@lru_cache(None)
def signatures():
    sig = pd.read_parquet(ROOT / "data" / "lake" / "gold" / "spectral_signatures.parquet").set_index("soc_class")
    order = ["Low <1%", "Moderate 1-2%", "High 2-4%", "Very high >4%"]
    cols = [str(w) for w in range(1350, 2551, 2)]
    return [(c, sig.loc[c, cols].to_numpy(float)) for c in order]


def label_ys(sigs, Y, gap=34):
    """End-of-line label positions, pushed apart so they never overlap."""
    ys = [Y(s[-1]) for _, s in sigs]
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = list(ys)
    for j in range(1, len(order)):
        prev, cur = order[j - 1], order[j]
        out[cur] = max(out[cur], out[prev] + gap)
    return out


def card_spectrum(lay, t, frame):
    d = ImageDraw.Draw(lay)
    x0, x1, y0, y1 = 300, 1620, 170, 700
    sigs = signatures()
    lo = min(s.min() for _, s in sigs) - 0.01
    hi = max(s.max() for _, s in sigs) + 0.01
    X = lambda i, n: x0 + (x1 - x0) * i / (n - 1)
    Y = lambda v: y1 - (v - lo) / (hi - lo) * (y1 - y0)
    ax = appear(t, 0.1)
    d.line((x0, y1 + 14, x1, y1 + 14), fill=rgba(DIM, ax), width=2)
    for wl, lab in [(1350, "1350 nm"), (1950, "1950 nm"), (2550, "2550 nm")]:
        px = x0 + (x1 - x0) * (wl - 1350) / 1200
        d.text((px, y1 + 30), lab, font=font("reg", 22), fill=rgba(DIM, ax), anchor="ma")
    for j, (wl, lab) in enumerate([(1414, "water / clay"), (1915, "water"), (2206, "clay minerals"), (2310, "organic C\u2013H")]):
        px = x0 + (x1 - x0) * (wl - 1350) / 1200
        a = appear(t, 2.6, 0.6)
        for yy in range(y0, y1, 14):
            d.line((px, yy, px, yy + 6), fill=rgba(DIM, 0.6 * a), width=1)
        d.text((px, y0 - 30 - 26 * (j % 2)), lab, font=font("reg", 19), fill=rgba(MUTED, a), anchor="ma")
    shades = [(243, 231, 204), (231, 207, 156), (214, 174, 104), (176, 128, 64)]
    names = ["Low carbon  <1%", "Moderate  1\u20132%", "High  2\u20134%", "Very high  >4%"]
    for k, (_, s) in enumerate(sigs):
        p = smooth((t - 0.5 - k * 0.35) / 2.2)
        n = len(s)
        m = max(2, int(n * p))
        pts = [(X(i, n), Y(s[i])) for i in range(0, m)]
        d.line(pts, fill=(*shades[k], 255), width=5, joint="curve")
        if p >= 1:
            a = appear(t, 0.5 + k * 0.35 + 2.2, 0.4)
            ly = label_ys(sigs, Y)[k]
            d.line((x1 + 4, Y(s[-1]), x1 + 14, ly), fill=rgba(shades[k], a), width=2)
            d.text((x1 + 20, ly), names[k], font=font("semi", 22), fill=rgba(shades[k], a), anchor="lm")


def card_data(lay, t, frame):
    d = ImageDraw.Draw(lay)
    tracked(d, (W / 2, 170), "THE DATA  \u00b7  SS4GG NIR SOIL SPECTROSCOPY (KAGGLE)", font("semi", 22), rgba(GREEN_SOFT, appear(t, 0.1)), 4)
    stats = [(1202, "", "real soil samples", "lab-measured carbon"), (601, "", "wavelengths each", "1350\u20132550 nm"),
             (214, "", "environmental variables", "climate, terrain, satellite"), (18, " yrs", "of sampling", "2001\u20132018, USA")]
    for i, (v, suf, lab, sub) in enumerate(stats):
        a = appear(t, 0.4 + i * 0.35, 0.6)
        cx = 300 + i * 440
        val = int(round(v * ease_out((t - 0.4 - i * 0.35) / 1.6)))
        d.text((cx, 430), f"{val:,}{suf}", font=font("black", 104), fill=rgba(WHITE if i else GOLD, a), anchor="mm")
        d.text((cx, 530), lab, font=font("semi", 30), fill=rgba(WHITE, a), anchor="mm")
        d.text((cx, 575), sub, font=font("reg", 24), fill=rgba(MUTED, a), anchor="mm")


def diagram_card(img_name):
    def f(lay, t, frame):
        im = asset(img_name)
        a = appear(t, 0.1, 0.7)
        maxw, maxh = 1500, 700
        sc = min(maxw / im.width, maxh / im.height)
        z = 0.97 + 0.03 * smooth(t / 7)
        w, h = int(im.width * sc * z), int(im.height * sc * z)
        x, y = (W - w) // 2, int(80 + (720 - h) / 2 + 16 * (1 - a))
        panel = Image.new("RGBA", (w + 80, h + 80), (0, 0, 0, 0))
        ImageDraw.Draw(panel).rounded_rectangle((0, 0, w + 79, h + 79), 24, fill=(255, 255, 255, int(255 * a)))
        lay.alpha_composite(panel, (x - 40, y - 40))
        pic = im.resize((w, h), Image.LANCZOS).convert("RGBA")
        pic.putalpha(int(255 * a))
        lay.alpha_composite(pic, (x, y))
    return f


def card_results(lay, t, frame):
    d = ImageDraw.Draw(lay)
    tracked(d, (W / 2, 110), "THE RESULTS", font("semi", 22), rgba(GREEN_SOFT, appear(t, 0.1)), 4)
    d.text((W / 2, 180), "Accurate, honest and hard to fool", font=font("bold", 54), fill=rgba(WHITE, appear(t, 0.25)), anchor="mm")
    tiles = [("0.79", "R\u00b2 accuracy", "79% of soil-carbon variation explained"),
             ("89.7%", "reliable ranges", "of true values inside the 90% interval"),
             ("11 / 11", "right decisions", "on simulated projects with known truth"),
             ("0", "false fraud alarms", "across all 1,202 real soil samples"),
             ("154", "automated tests", "all passing \u2014 unit to browser"),
             ("64\u00d7", "more data", "scored in only 1.4\u00d7 the time (Spark)")]
    for i, (big, head, sub) in enumerate(tiles):
        a = appear(t, 0.7 + i * 0.28, 0.6)
        col, row = i % 3, i // 3
        x0, y0 = 180 + col * 530, 270 + row * 300 + 18 * (1 - a)
        d.rounded_rectangle((x0, y0, x0 + 500, y0 + 270), 22, fill=(255, 255, 255, int(16 * a)), outline=(255, 255, 255, int(38 * a)), width=2)
        d.text((x0 + 40, y0 + 30), big, font=font("black", 80), fill=rgba(GOLD if i in (0, 2) else WHITE, a))
        d.text((x0 + 40, y0 + 150), head, font=font("bold", 32), fill=rgba(WHITE, a))
        d.text((x0 + 40, y0 + 200), sub, font=font("reg", 23), fill=rgba(MUTED, a))


def card_honest(lay, t, frame):
    d = ImageDraw.Draw(lay)
    tracked(d, (W / 2, 190), "HONEST BY DESIGN", font("semi", 22), rgba(GREEN_SOFT, appear(t, 0.1)), 4)
    d.text((W / 2, 270), "What the research found", font=font("bold", 56), fill=rgba(WHITE, appear(t, 0.25)), anchor="mm")
    pts = [("Spectral models capture only ~35\u201355% of a real carbon change.", "So spectra audit the lab data instead of replacing it \u2014 a hybrid design."),
           ("Location and year are left out of the model on purpose.", "A re-sampled field is judged by its soil, not by where it is."),
           ("The carbon projects are simulated from real, held-out spectra.", "Clearly labelled \u2014 real field re-measurements are the next step.")]
    for i, (a_, b_) in enumerate(pts):
        a = appear(t, 1.0 + i * 0.9, 0.6)
        y = 400 + i * 150 + 14 * (1 - a)
        d.ellipse((300, y + 10, 322, y + 32), fill=rgba(GREEN, a))
        d.text((350, y), a_, font=font("semi", 34), fill=rgba(WHITE, a))
        d.text((350, y + 52), b_, font=font("reg", 27), fill=rgba(MUTED, a))


def card_close(lay, t, frame):
    a, b, c, e = appear(t, 0.2), appear(t, 0.8), appear(t, 1.5), appear(t, 2.2)
    lg = logo(120).copy()
    lg.putalpha(lg.getchannel("A").point(lambda v: int(v * a)))
    lay.alpha_composite(lg, (int(W / 2 - lg.width / 2), 230))
    d = ImageDraw.Draw(lay)
    d.text((W / 2, 430), "CarbonVerify", font=font("bold", 92), fill=rgba(WHITE, b), anchor="mm")
    d.text((W / 2, 530), "Measure it.  Verify it.  Trust it.", font=font("light", 48), fill=rgba(GOLD, c), anchor="mm")
    d.text((W / 2, 660), "Automated Carbon Credit Verification & Soil Organic Carbon Mapping", font=font("reg", 30), fill=rgba(MUTED, e), anchor="mm")
    tracked(d, (W / 2, 715), "BIG DATA TECHNOLOGY PROJECT  \u00b7  2026", font("semi", 20), rgba(GREEN_SOFT, e), 4)
    if TEAM:
        d.text((W / 2, 790), TEAM, font=font("reg", 28), fill=rgba(WHITE, e), anchor="mm")


class Responsive:
    """Dark-mode desktop window + phone, side by side."""
    dur = 5.5
    beats = [(0, "Built for everyone", "Light or dark. Desktop or phone.", "Responsive web app \u2014 every page tested at phone width")]

    def render(self, t):
        frame = background().copy()
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        a = appear(t, 0.1, 0.7)
        desk = asset("dark_report").resize((1120, 630), Image.LANCZOS) if not hasattr(self, "_d") else self._d
        self._d = desk
        dx, dy = 150, 150 + int(20 * (1 - a))
        d.rounded_rectangle((dx - 8, dy - 8, dx + 1128, dy + 638), 18, fill=(40, 46, 42, int(255 * a)))
        frame.alpha_composite(lay)
        frame.paste(desk, (dx, dy))
        ph = asset("phone_report")
        if not hasattr(self, "_p"):
            self._p = ph.resize((330, int(330 * ph.height / ph.width)), Image.LANCZOS)
        p = self._p
        b = appear(t, 0.6, 0.7)
        px, py = 1390, 110 + int(30 * (1 - b))
        lay2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d2 = ImageDraw.Draw(lay2)
        d2.rounded_rectangle((px - 16, py - 16, px + p.width + 16, py + p.height + 16), 48, fill=(18, 20, 19, int(255 * b)), outline=(90, 96, 92, int(255 * b)), width=3)
        frame.alpha_composite(lay2)
        m = Image.new("L", p.size, 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, p.width - 1, p.height - 1), 34, fill=int(255 * b))
        frame.paste(p, (px, py), m)
        cap = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        caption_block(cap, t, self.beats)
        frame.alpha_composite(cap)
        return frame


# ------------------------------------------------------------------ storyboard
def storyboard():
    f = full
    return [
        Card(6.6, card_hook),
        Card(5.0, card_title),
        Card(6.5, card_problem),
        Card(8.0, card_spectrum, [(0.2, "The idea", "Let light measure the carbon",
                                  "Near-infrared light reveals soil chemistry \u2014 each carbon level leaves its own spectral fingerprint")]),
        Card(6.0, card_data),
        Card(6.5, diagram_card("diagram_overview"), [(0.3, "What we built", "Two components, one platform",
                                                    "\u2460 Predict and map soil carbon     \u2461 Automatically verify carbon-credit claims")]),
        Card(7.5, diagram_card("diagram_arch"), [(0.3, "Engineering", "Built like a production big-data system",
                                                "Apache Spark  \u00b7  bronze \u2192 silver \u2192 gold Parquet lakehouse  \u00b7  12 quality rules  \u00b7  ML  \u00b7  audit ledger")]),
        Screen("overview", 8.0, [(0, f("overview")), (3.2, f("overview")), (6.5, fit("overview", "kpis", 60))],
               [(0.2, "The platform", "One dashboard, every number live", "8-page web app on a FastAPI backend, computed straight from the data pipeline")],
               [(3.4, 8.0, "kpis")], url="overview"),
        Screen("map", 7.0, [(0, (0, 0, 1920)), (7, (330, 200, 1350))],
               [(0.2, "Component 1 \u00b7 Mapping", "Soil carbon, mapped across the USA", "Lab-measured SOC at 1,202 sites + an interpolated surface, filterable by depth")],
               url="map"),
        Screen("map_uncertainty", 4.8, [(0, (330, 200, 1350)), (4.8, (380, 230, 1250))],
               [(0.1, "Component 1 \u00b7 Mapping", "\u2026and how sure we are, everywhere", "Every prediction carries a 90% conformal interval \u2014 darker blue means less certain")],
               url="map"),
        Screen("lab", 8.0, [(0, (0, 0, 1920)), (2.6, fit("lab", "spectrum", 30)), (5.2, fit("lab", "prediction", 40))],
               [(0.2, "Component 1 \u00b7 Prediction", "Any spectrum in. Carbon out \u2014 with honest uncertainty",
                 "SNV + derivative preprocessing \u2192 PLSR + LightGBM ensemble \u2192 90% range + applicability-domain check")],
               [(5.4, 8.0, "prediction")], url="lab"),
        Screen("lab_batch", 4.6, [(0, (0, 0, 1920)), (4.6, (240, 60, 1640))],
               [(0.1, "Component 1 \u00b7 Prediction", "Thousands of samples at once", "Upload a CSV of spectra, download predictions \u2014 Spark scores 6,000+ spectra per second")],
               url="lab"),
        Screen("model", 8.5, [(0, f("model")), (2.0, fit("model", "leaderboard", 30)), (5.2, fit("model", "r2", 30))],
               [(0.2, "The science", "Seven models tested. The best one kept.",
                 "R\u00b2 0.79 under random CV  \u00b7  0.69 on unseen regions  \u00b7  spectra beat satellite data alone (0.53)")],
               [(2.2, 4.9, "leaderboard"), (5.4, 8.5, "r2")], url="model"),
        Screen("registry", 6.5, [(0, f("registry")), (6.5, fit("registry", "table", 20))],
               [(0.2, "Component 2 \u00b7 Verification", "Eleven carbon projects, audited automatically",
                 "Each submits soil samples + its claim \u2014 the engine returns a decision in seconds")],
               url="verify"),
        Card(7.0, diagram_card("diagram_verify"), [(0.3, "Component 2 \u00b7 Verification", "How every claim is judged",
                                                  "Re-measure from spectra \u2192 audit lab data \u2192 11 checks \u2192 conservative credits (Verra VM0042 / IPCC 2006)")]),
        Screen("p001", 7.5, [(0, f("p001")), (2.0, fit("p001", "verdict", 40)), (4.6, fit("p001", "waterfall", 40))],
               [(0.2, "Case 1 \u00b7 Honest project", "Honest claim \u2192 Verified", "Paired re-measurement of 20 plots  \u00b7  credits from the 90% lower confidence bound")],
               [(2.1, 4.4, "verdict"), (4.8, 7.5, "waterfall")], url="verify/CV-2024-001"),
        Screen("p007", 9.5, [(0, f("p007")), (1.8, fit("p007", "verdict", 40)), (4.0, fit("p007", "c08", 60)), (6.8, fit("p007", "pairs", 30))],
               [(0.2, "Case 2 \u00b7 Tampered lab data", "Inflated lab results? Caught.",
                 "Lab values ran 28% above what the spectra support (p \u2248 2\u00d710\u207b\u00b9\u00b9) \u2192 flagged, 0 credits issued")],
               [(1.9, 3.8, "verdict"), (4.2, 6.6, "c08"), (7.0, 9.5, "pairs")], url="verify/CV-2024-007"),
        Screen("p006", 6.0, [(0, fit("p006", "verdict", 40)), (2.2, fit("p006", "c03", 70))],
               [(0.2, "Case 3 \u00b7 Recycled samples", "Copied samples? Rejected.",
                 "Disguised copies detected even after rescaling \u2014 with zero false alarms on 1,202 real samples")],
               [(2.4, 6.0, "c03")], url="verify/CV-2024-006"),
        Screen("submit_form", 4.8, [(0, (0, 0, 1920)), (2.0, fit("submit_form", "form", 30))],
               [(0.2, "Try it", "Anyone can submit a project", "Upload a CSV of soil samples, declare the claim, press verify")],
               url="verify/new"),
        Screen("submit_result", 5.0, [(0, fit("submit_result", "verdict", 40)), (5.0, fit("submit_result", "waterfall", 60))],
               [(0.1, "Try it", "A decision in seconds", "Verified \u2014 and written straight into the audit ledger")],
               [(0.4, 5.0, "verdict")], url="verify/USR"),
        Screen("certificate", 4.8, [(0, fit("certificate", "cert", 20)), (4.8, fit("certificate", "seal", 260))],
               [(0.2, "Trust layer", "A certificate for every decision", "Printable statement carrying the report hash and its ledger block hash")],
               url="certificate"),
        Screen("ledger_tamper", 7.0, [(0, (0, 0, 1920)), (2.4, fit("ledger_tamper", "demo", 40))],
               [(0.2, "Trust layer", "Tamper-evident by design", "Every decision is SHA-256 hash-chained to the one before it"),
                (2.6, "Trust layer", "Change one number \u2014 the chain breaks", "Editing block #2 on a copy is detected instantly; the real ledger stays intact")],
               [(2.8, 7.0, "demo")], url="ledger"),
        Screen("pipeline", 8.0, [(0, f("pipeline")), (2.2, fit("pipeline", "flow", 30)), (5.0, fit("pipeline", "scale", 40))],
               [(0.2, "Big data engineering", "Engineered to scale", "Spark ETL in 11 stages  \u00b7  12/12 data-quality rules  \u00b7  64\u00d7 more data in 1.4\u00d7 the time")],
               [(2.4, 4.8, "flow"), (5.2, 8.0, "scale")], url="pipeline"),
        Responsive(),
        Card(8.5, card_results),
        Card(9.0, card_honest),
        Card(7.0, card_close),
    ]


# ------------------------------------------------------------------ timeline, audio, encoding
def timeline(scenes):
    starts, t = [], 0.0
    for s in scenes:
        starts.append(t)
        t += s.dur - XF
    return starts, t + XF


def frame_at(scenes, starts, T):
    live = [(s, T - st) for s, st in zip(scenes, starts) if st <= T < st + s.dur]
    if len(live) == 1:
        return live[0][0].render(live[0][1]).convert("RGB")
    (a, ta), (b, tb) = live[-2], live[-1]
    return Image.blend(a.render(ta).convert("RGB"), b.render(tb).convert("RGB"), smooth(tb / XF))


def music(total, path):
    """A quiet, warm ambient bed: slow pad chords, soft bass and a sparse pluck."""
    sr = 44100
    n = int(total * sr)
    t = np.arange(n) / sr
    out = np.zeros(n)
    chords = [[261.63, 329.63, 392.0, 493.88], [220.0, 261.63, 329.63, 392.0],
              [174.61, 220.0, 261.63, 329.63], [196.0, 246.94, 293.66, 392.0]]
    bar = 6.0
    for i in range(int(total / bar) + 1):
        ch = chords[i % 4]
        s0, s1 = int(i * bar * sr), min(n, int((i + 1) * bar * sr + 1.5 * sr))
        if s0 >= n:
            break
        tt = t[s0:s1] - i * bar
        env = np.minimum(1, tt / 1.8) * np.exp(-np.maximum(0, tt - bar + 0.5) / 0.9)
        for f in ch:
            out[s0:s1] += env * (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 1.003 * tt)) * 0.06
        out[s0:s1] += env * np.sin(2 * np.pi * ch[0] / 2 * tt) * 0.08
        for k in range(4):                                    # sparse pluck arpeggio
            p0 = s0 + int(k * 1.5 * sr)
            p1 = min(n, p0 + int(1.4 * sr))
            if p0 >= n:
                break
            pt = t[p0:p1] - t[p0]
            out[p0:p1] += np.sin(2 * np.pi * ch[(k + 1) % 4] * 2 * pt) * np.exp(-pt * 3.2) * 0.035
    k = np.ones(40) / 40
    out = np.convolve(out, k, mode="same")
    fade = np.minimum(1, t / 3) * np.minimum(1, (total - t) / 4)
    out = out * fade
    out = out / (np.abs(out).max() + 1e-9) * 0.22
    st = np.stack([out, np.roll(out, 300)], 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((st * 32767).astype(np.int16).tobytes())


def srt(scenes, starts, path):
    def ts(x):
        h, r = divmod(x, 3600); m, s = divmod(r, 60)
        return f"{int(h):02}:{int(m):02}:{int(s):02},{int((s % 1) * 1000):03}"
    items = []
    for s, st in zip(scenes, starts):
        beats = getattr(s, "beats", [])
        for i, (t0, _, head, sub) in enumerate(beats):
            end = beats[i + 1][0] if i + 1 < len(beats) else s.dur - XF
            items.append((st + t0, st + end, head + (f"\n{sub}" if sub else "")))
    path.write_text("\n".join(f"{i + 1}\n{ts(a)} --> {ts(b)}\n{txt}\n" for i, (a, b, txt) in enumerate(items)), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stills", action="store_true")
    args = ap.parse_args()
    scenes = storyboard()
    starts, total = timeline(scenes)
    print(f"{len(scenes)} scenes, {total:.1f} s, {int(total * FPS)} frames")
    if args.stills:
        d = ROOT / "video" / "stills"
        d.mkdir(exist_ok=True)
        for i, (s, st) in enumerate(zip(scenes, starts)):
            frame_at(scenes, starts, st + min(s.dur * 0.72, s.dur - XF - 0.05)).save(d / f"{i:02d}.png")
        print("stills written")
        return
    import imageio_ffmpeg
    OUT.mkdir(exist_ok=True)
    wav = ROOT / "video" / "music.wav"
    music(total, wav)
    mp4 = OUT / "CarbonVerify_Showcase.mp4"
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "slow",
           "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nframes = int(total * FPS)
    for i in range(nframes):
        T = i / FPS
        fr = frame_at(scenes, starts, T)
        proc.stdin.write(fr.tobytes())
        if i % 300 == 0:
            print(f"  {i}/{nframes} frames ({T:.0f}s)", flush=True)
        if i == int(starts[1] * FPS + 3.2 * FPS):
            fr.save(OUT / "CarbonVerify_Showcase_poster.png")
    proc.stdin.close()
    proc.wait()
    srt(scenes, starts, OUT / "CarbonVerify_Showcase.srt")
    print(f"done -> {mp4} ({mp4.stat().st_size / 1e6:.1f} MB)")
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
