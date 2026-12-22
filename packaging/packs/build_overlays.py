"""Build the downloadable overlay-effect packs procedurally with FFmpeg only (no downloads; our own CC0 content).

Usage:
    python packaging/packs/build_overlays.py <out_dir> [effect-id ...]               # the packs-2 batch (16 effects)
    python packaging/packs/build_overlays.py --tag packs-3 <out_dir> [effect-id ...]  # the packs-3 batch (22 effects)
    python packaging/packs/build_overlays.py --sample <fx-sample.jpg>      # writes the Effects-tab sample image

Every effect is a short seamless loop (particles wrap around, lights use whole sine periods) on a BLACK background,
meant for the "screen" blend mode, encoded as H.264. Output per effect: `overlay-<id>.zip` holding `<id>.mp4`, `<id>.jpg`
(a preview of the effect over the sample image) and `LICENSE.txt`. Random positions come from a seeded generator, so
rebuilding gives the same frames. Prints the catalog fields (size_bytes, sha256, preview) as JSON for catalog.json.
"""
import base64
import hashlib
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

W, H, FPS, SECONDS = 720, 1280, 24, 5
TAGS = ("packs-2", "packs-3")      # one GitHub release per batch; published batches never change
DEFAULT_TAG = "packs-2"


def release_url(tag):
    return f"https://github.com/DaniellRG/ClipForge/releases/download/{tag}"


PREVIEW_SIZE, PREVIEW_MAX = 192, 6500        # square preview; the catalog accepts up to 8 KB, kept lower so 16 of them stay small
LICENSE = """ClipForge overlay effects
Copyright (c) ClipForge. Generated procedurally with FFmpeg for this project.
Released under CC0 1.0 Universal (public domain dedication): https://creativecommons.org/publicdomain/zero/1.0/
Use, modify and redistribute freely, no attribution required. Attribution when shown: "ClipForge".
"""

# Sprite alpha shapes (X, Y are pixel coordinates inside the sprite; d is the normalised distance from its centre).
_D = "hypot(X-W/2+.5,Y-H/2+.5)/(W/2)"
SPRITES = {
    "disc": (128, 128, f"255*clip((1-{_D})*6,0,1)"),
    "glow": (128, 128, f"255*pow(clip(1-{_D},0,1),2)"),
    "bokeh": (128, 128, f"255*clip((1-{_D})*10,0,1)*(.45+.55*pow({_D},2))"),
    "ring": (128, 128, f"255*max(clip(1-abs({_D}-.85)*14,0,1),.12*clip((.85-{_D})*8,0,1))"),
    "star": (128, 128, "255*max(clip((1-(pow(abs(X-63.5)/63.5,.55)+pow(abs(Y-63.5)/63.5,.55)))*4,0,1),"
                       f".5*pow(clip(1-{_D}*1.6,0,1),2))"),
    "rect": (96, 96, "255"),
    "streak": (16, 128, "255*clip(1-abs(X-7.5)/7.5,0,1)*pow(Y/127,1.4)"),
    "shoot": (256, 16, "255*pow(1-X/255,2.2)*clip(1-abs(Y-7.5)/7.5,0,1)"),
    "dot": (16, 16, "255*clip((1-hypot(X-7.5,Y-7.5)/8)*3,0,1)"),
    "leaf": (64, 128, "255*clip((pow(sin(PI*clip(Y/127,0,1)),.75)*.92-abs((X-31.5)/32))*8,0,1)*(1-.35*clip(1-abs((X-31.5)/32)*14,0,1))"),
    "petal": (64, 96, "255*clip((.95*pow(sin(PI*pow(clip(Y/95,0,1),.75)),.8)-abs((X-31.5)/32))*8,0,1)"),
    "coin": (128, 128, f"255*clip((1-{_D})*6,0,1)*(1-.5*clip(1-abs({_D}-.62)*14,0,1))"),
    "heart": (128, 128, "255*clip(-(pow(pow((X-63.5)/46,2)+pow(-(Y-70)/46,2)-1,3)-pow((X-63.5)/46,2)*pow(-(Y-70)/46,3))*8,0,1)"),
}
PALETTES = {
    "white": [(255, 255, 255)],
    "snow": [(255, 255, 255), (225, 238, 255)],
    "rain": [(190, 215, 255), (230, 240, 255)],
    "bokeh": [(255, 214, 140), (255, 160, 190), (150, 220, 255), (255, 255, 235), (200, 170, 255)],
    "gold": [(255, 224, 140), (255, 255, 255), (255, 200, 90)],
    "confetti": [(255, 77, 109), (255, 190, 11), (58, 134, 255), (6, 214, 160), (255, 255, 255), (199, 125, 255)],
    "bubble": [(210, 240, 255), (235, 255, 250)],
    "ember": [(255, 150, 40), (255, 100, 20), (255, 210, 90)],
    "spark": [(255, 190, 70), (255, 235, 150), (255, 140, 40)],
    "heart": [(255, 70, 110), (255, 130, 160), (255, 255, 255), (230, 40, 90)],
    "star": [(255, 255, 255), (255, 240, 200), (210, 225, 255)],
    "firefly": [(190, 255, 120), (255, 245, 150), (220, 255, 170)],
    "autumn": [(255, 150, 40), (240, 90, 30), (255, 200, 60), (220, 120, 40), (255, 120, 60)],
    "petal": [(255, 190, 210), (255, 225, 235), (255, 150, 185), (255, 255, 255)],
    "coin": [(255, 208, 64), (255, 232, 120), (255, 176, 30)],
    "matrix": [(60, 255, 120), (170, 255, 200), (0, 210, 90)],
    "dust": [(255, 240, 200), (255, 225, 160), (255, 255, 240)],
    "glitter": [(255, 255, 255), (255, 224, 140), (255, 190, 220), (190, 230, 255)],
}


class Graph:
    """Collects filtergraph pieces: a base stream plus sprites overlaid on top of it, written to a filter script."""

    def __init__(self, seconds, rng):
        self.T, self.rng, self.parts, self.n, self.cur, self.windows = seconds, rng, [], 0, None, []

    def base(self, chain):
        self.parts.append(f"{chain}[b0]")
        self.cur = "b0"

    def black(self):
        self.base(f"color=c=black:s={W}x{H}:r={FPS}:d={self.T},format=yuv420p")

    def sprite(self, kind, size_w, size_h=None, color=(255, 255, 255), alpha=1.0, angle=0.0, fade=None):
        """One looping RGBA sprite stream; returns its label. Scaling, tint and rotation are applied once, before the loop.
        fade=(t0, life, fade_in, fade_out) makes it appear and vanish smoothly inside that window (transparent outside)."""
        w, h, a = SPRITES[kind]
        size_h = size_h or (size_w if w == h else max(2, round(size_w * h / w)))
        label = f"s{self.n}"
        self.n += 1
        chain = (f"color=c=black:s={w}x{h}:r={FPS}:d=0.04,format=gbrap,geq=r=255:g=255:b=255:a='{a}',"
                 f"format=rgba,scale={int(size_w)}:{int(size_h)}:flags=bicubic")
        if angle:
            chain += f",rotate={angle:.4f}:ow=rotw({angle:.4f}):oh=roth({angle:.4f}):c=black@0"
        r, g, b = color
        chain += f",colorchannelmixer=rr={r / 255:.3f}:gg={g / 255:.3f}:bb={b / 255:.3f}:aa={alpha:.3f},loop=loop=-1:size=1"
        if fade:
            t0, life, fin, fout = fade
            chain += (f",fade=t=in:st={t0:.3f}:d={fin:.3f}:alpha=1,fade=t=out:st={t0 + life - fout:.3f}:d={fout:.3f}:alpha=1")
        self.parts.append(chain + f"[{label}]")
        return label

    def overlay(self, label, x, y, enable=None):
        out = f"b{self.n}"
        self.n += 1
        en = f":enable='{enable}'" if enable else ""
        self.parts.append(f"[{self.cur}][{label}]overlay=x='{x}':y='{y}'{en}:format=auto:shortest=0[{out}]")
        self.cur = out

    def add(self, chain_from_cur):
        """Append a filter chain that reads the current stream (a drawbox, a noise pass...)."""
        out = f"b{self.n}"
        self.n += 1
        self.parts.append(f"[{self.cur}]{chain_from_cur}[{out}]")
        self.cur = out

    def script(self):
        return ";\n".join(self.parts + [f"[{self.cur}]format=yuv420p[out]"])


def colour(rng, palette):
    return rng.choice(PALETTES[palette])


def fall(g, kind, count, size, speed_k, palette, sway=(10, 40), alpha=(.6, 1), up=False, drift=0, angle=0.0, aspect=None, tilt=False):
    """Particles that wrap around the frame; speed_k whole screen heights per loop so the loop is seamless."""
    for _ in range(count):
        s = g.rng.uniform(*size)
        sh = s * aspect if aspect else None
        ang = angle + (g.rng.uniform(-.9, .9) if tilt else 0)
        lab = g.sprite(kind, s, sh, colour(g.rng, palette), g.rng.uniform(*alpha), ang)
        ext = max(s, sh or s) * 1.5
        P, PX = H + 2 * ext, W + 2 * ext
        k = speed_k if isinstance(speed_k, int) else g.rng.choice(speed_k)
        A = g.rng.uniform(*sway)
        ph, kx = g.rng.random(), g.rng.choice([1, 1, 2])
        y0, x0 = g.rng.uniform(0, P), g.rng.uniform(A, PX - A)
        run_t = f"({g.T}-t)" if up else "t"
        yt = f"mod({y0:.1f}+{k * P / g.T:.2f}*{run_t},{P:.1f})-{ext:.1f}"
        xt = f"mod({x0:.1f}+{A:.1f}*sin(2*PI*({kx}*t/{g.T}+{ph:.3f}))+{drift * PX / g.T:.2f}*t,{PX:.1f})-{ext:.1f}"
        g.overlay(lab, xt, yt)


def drift(g, kind, count, size, palette, move=(20, 60), alpha=(.3, 1), blink=None):
    """Particles that stay around their spot, swaying in whole sine periods; optional blink windows."""
    for _ in range(count):
        s = g.rng.uniform(*size)
        lab = g.sprite(kind, s, None, colour(g.rng, palette), g.rng.uniform(*alpha))
        x0, y0 = g.rng.uniform(0, W - s), g.rng.uniform(0, H - s)
        ax, ay = g.rng.uniform(*move), g.rng.uniform(*move)
        p1, p2 = g.rng.random(), g.rng.random()
        xt = f"{x0:.1f}+{ax:.1f}*sin(2*PI*(t/{g.T}+{p1:.3f}))"
        yt = f"{y0:.1f}+{ay:.1f}*sin(2*PI*(t/{g.T}+{p2:.3f}))"
        en = None
        if blink:
            period = g.T / g.rng.choice([2, 3, 4, 5])
            en = f"lt(mod(t+{g.rng.uniform(0, period):.2f},{period:.3f}),{blink * period:.3f})"
        g.overlay(lab, xt, yt, en)


def boxes(g, count, wr, hr, palette_colors, alpha, dur, fully=False, ys=(0, H)):
    """Short-lived rectangles (scratches, glitch blocks, noise lines) switched on by time windows."""
    for _ in range(count):
        w, h = g.rng.randint(*wr), g.rng.randint(*hr)
        x = g.rng.randint(0, W - min(w, W - 1)) if not fully else 0
        y = g.rng.randint(int(ys[0]), max(int(ys[0]), int(ys[1]) - h))
        t0 = g.rng.uniform(0, g.T - dur[1])
        t1 = t0 + g.rng.uniform(*dur)
        c = g.rng.choice(palette_colors)
        g.windows.append((t0, t1))
        g.add(f"drawbox=x={x}:y={y}:w={w}:h={h}:color={c}@{g.rng.uniform(*alpha):.2f}:t=fill:enable='between(t,{t0:.2f},{t1:.2f})'")


def lowres_base(g, r, gg, b, lw=90, lh=160, post=""):
    """Smooth full-frame light drawn per pixel at low resolution (geq) and scaled up; whole sine periods keep it looping."""
    g.base(f"color=c=black:s={lw}x{lh}:r={FPS}:d={g.T},format=gbrp,geq=r='{r}':g='{gg}':b='{b}',"
           f"scale={W}:{H}:flags=bicubic{post},format=yuv420p")


# ---------- the effects ----------
def eff_nieve(g):
    g.black()
    fall(g, "disc", 46, (5, 11), 1, "snow", sway=(8, 24), alpha=(.45, .8))
    fall(g, "disc", 24, (12, 22), 2, "snow", sway=(14, 40), alpha=(.65, .95))
    fall(g, "glow", 9, (34, 60), 3, "snow", sway=(20, 50), alpha=(.4, .7))


def eff_lluvia(g):
    g.black()
    fall(g, "streak", 70, (3, 5), 6, "rain", sway=(0, 1), alpha=(.28, .55), drift=-0.0, angle=0.16, aspect=17)
    fall(g, "streak", 26, (5, 8), 8, "rain", sway=(0, 1), alpha=(.45, .75), angle=0.16, aspect=21)


def eff_bokeh(g):
    g.black()
    drift(g, "bokeh", 22, (60, 170), "bokeh", move=(25, 70), alpha=(.18, .5))
    drift(g, "glow", 14, (30, 80), "bokeh", move=(20, 60), alpha=(.25, .6))


def eff_luz_pelicula(g):
    T = g.T
    ph = lambda k, p: f"(2*PI*({k}*T/{T})+{p})"
    blob = lambda cx, cy, r: f"exp(-(pow(X/W-({cx}),2)+pow(Y/H-({cy}),2))/{r})"
    b1 = f"((.55+.45*sin({ph(1, .4)})))*{blob(f'.08+.12*sin({ph(1, 1.1)})', f'.25+.2*sin({ph(1, 2.2)})', .22)}"
    b2 = f"(.6+.4*sin({ph(1, 2.7)}))*{blob(f'.95-.12*sin({ph(1, .5)})', f'.7+.18*sin({ph(1, 3.3)})', .26)}"
    b3 = f"(.55+.45*sin({ph(2, 1.3)}))*{blob(f'.5+.3*sin({ph(1, 4.1)})', f'1.0-.1*sin({ph(1, 5.0)})', .17)}"
    lowres_base(g, f"255*clip({b1}*1.0+{b2}*.95+{b3}*.8,0,1)", f"255*clip({b1}*.42+{b2}*.12+{b3}*.75,0,1)",
                f"255*clip({b1}*.08+{b2}*.45+{b3}*.1,0,1)", post=",gblur=sigma=6")


def eff_polvo_rayas(g):
    g.base(f"color=c=black:s={W // 2}x{H // 2}:r={FPS}:d={g.T},format=gray,noise=alls=26:allf=t+u:all_seed=11,"
           f"lutyuv=y='clip((val-36)*0.9,0,110)',scale={W}:{H}:flags=neighbor,format=yuv420p")
    boxes(g, 40, (1, 3), (260, 980), ["white", "0xE8E0C8"], (.45, .85), (.08, .3))
    drift(g, "dot", 90, (3, 11), "white", move=(0, 2), alpha=(.55, 1), blink=.2)
    boxes(g, 6, (8, 26), (1, 2), ["white"], (.5, .9), (.04, .12))


def eff_confeti(g):
    g.black()
    fall(g, "rect", 46, (13, 24), (1, 2), "confetti", sway=(18, 55), alpha=(.85, 1), aspect=.55, tilt=True)
    fall(g, "rect", 20, (8, 14), (2, 3), "confetti", sway=(10, 30), alpha=(.7, 1), aspect=.5, tilt=True)


def eff_particulas(g):
    g.black()
    drift(g, "star", 26, (16, 52), "gold", move=(8, 26), alpha=(.6, 1), blink=.55)
    fall(g, "glow", 30, (10, 26), 1, "gold", sway=(10, 30), alpha=(.35, .8), up=True)
    drift(g, "dot", 40, (4, 9), "white", move=(6, 20), alpha=(.6, 1), blink=.5)


def eff_burbujas(g):
    g.black()
    fall(g, "ring", 22, (36, 120), (1, 2), "bubble", sway=(18, 45), alpha=(.55, .95), up=True)
    fall(g, "ring", 16, (14, 34), 2, "bubble", sway=(10, 28), alpha=(.5, .9), up=True)


def eff_humo(g):
    T = g.T
    ph = lambda k, p: f"(2*PI*{k}*T/{T}+{p})"
    n = (f"(sin(X*.16+Y*.06+{ph(1, 0)})+sin(X*.05-Y*.13+{ph(1, 1.7)})+sin((X+Y)*.09+{ph(2, 3.1)})"
         f"+.7*sin(X*.31-Y*.04+{ph(1, 4.4)}))/3.7")
    lum = f"255*clip((.5+.5*{n})*(.2+.8*Y/H)*.42,0,1)"
    lowres_base(g, f"{lum}*.88", f"{lum}*.93", lum, post=",gblur=sigma=5")


def eff_brasas(g):
    T = g.T
    glow = f"pow(clip((Y/H-.62)/.38,0,1),1.6)*(.72+.28*sin(2*PI*(2*T/{T})+X*.4+Y*.2))"
    lowres_base(g, f"255*clip({glow}*1.0,0,1)", f"255*clip({glow}*.38,0,1)", f"255*clip({glow}*.06,0,1)", post=",gblur=sigma=4")
    fall(g, "glow", 34, (7, 20), (2, 3), "ember", sway=(25, 70), alpha=(.6, 1), up=True)
    fall(g, "dot", 40, (3, 7), (3, 4), "ember", sway=(15, 45), alpha=(.7, 1), up=True)


def eff_estrellas(g):
    g.black()
    drift(g, "star", 34, (14, 40), "star", move=(2, 6), alpha=(.55, 1), blink=.6)
    starts = [0.15, 1.1, 2.0, 3.0, 3.8]
    for i, t0 in enumerate(starts):
        life = min(.9, g.T - t0 - .05)
        vx, vy = -g.rng.uniform(950, 1250), g.rng.uniform(520, 760)
        ang = -math.atan2(vy, -vx)
        lab = g.sprite("shoot", g.rng.uniform(190, 280), None, (255, 255, 255), 1.0, ang)
        x0, y0 = g.rng.uniform(380, W + 120), g.rng.uniform(-60, 320)
        g.overlay(lab, f"{x0:.0f}+({vx:.0f})*(t-{t0})", f"{y0:.0f}+({vy:.0f})*(t-{t0})", f"between(t,{t0},{t0 + life:.2f})")


def eff_vhs(g):
    T = g.T
    band = f"pow(clip(1-abs(Y/H-(T/{T}-floor(T/{T})))*9,0,1),2)"
    band2 = f"pow(clip(1-abs(Y/H-(2*T/{T}+.35-floor(2*T/{T}+.35)))*30,0,1),2)"
    lowres_base(g, f"255*clip({band}*.55+{band2}*.4,0,1)", f"255*clip({band}*.6+{band2}*.4,0,1)", f"255*clip({band}*.75+{band2}*.6,0,1)",
                lw=90, lh=320, post=",gblur=sigma=1")
    g.add("drawgrid=x=0:y=0:w=720:h=4:t=1:c=white@0.1")
    boxes(g, 50, (60, 520), (2, 5), ["white", "cyan", "0xFF3DAA"], (.4, .9), (.08, .22))
    g.add(f"noise=alls=14:allf=t+u:all_seed=5")


def eff_falla(g):
    g.black()
    cols = ["cyan", "0xFF2D95", "white", "0x39FF14", "0xFFEE00"]
    boxes(g, 40, (120, 700), (6, 70), cols, (.55, .95), (.1, .3))
    boxes(g, 30, (30, 200), (30, 160), cols, (.5, .9), (.08, .2))
    boxes(g, 16, (719, 720), (1, 4), ["white"], (.4, .8), (.04, .1), fully=True)


def eff_corazones(g):
    g.black()
    fall(g, "heart", 20, (30, 86), (1, 2), "heart", sway=(18, 50), alpha=(.7, 1), up=True)
    fall(g, "heart", 14, (16, 30), 2, "heart", sway=(10, 30), alpha=(.6, .95), up=True)


def eff_rayos(g):
    T = g.T
    ang = "atan2(Y/H-(-.12),X/W*0.5625-(-.05))"          # 9:16 aspect folded in, light source above the top-left corner
    dist = "hypot(Y/H-(-.12),X/W*0.5625-(-.05))"
    r1 = f"pow(.5+.5*sin(11*{ang}+2*PI*T/{T}),3)"
    r2 = f"pow(.5+.5*sin(19*{ang}-2*PI*T/{T}+1),4)*.7"
    fall_ = f"clip(1.15-{dist}*.9,0,1)"
    lum = f"({r1}*.75+{r2})*{fall_}"
    lowres_base(g, f"255*clip({lum}*1.0,0,1)", f"255*clip({lum}*.9,0,1)", f"255*clip({lum}*.68,0,1)", post=",gblur=sigma=3")


def eff_chispas(g):
    g.black()
    fall(g, "streak", 46, (3, 5), (3, 4), "spark", sway=(4, 14), alpha=(.7, 1), angle=-0.3, aspect=6)
    fall(g, "glow", 40, (8, 20), (2, 3), "spark", sway=(10, 30), alpha=(.6, 1), angle=0)
    fall(g, "dot", 30, (4, 8), 4, "spark", sway=(6, 20), alpha=(.8, 1))


# ---------- packs-3 helpers ----------
def mono_base(g, lum, lut="r='val':g='val':b='val'", lw=90, lh=160, post=""):
    """Grey intensity drawn per pixel at low resolution (geq lum), scaled up and coloured with a per-channel ramp (lutrgb)."""
    g.base(f"color=c=black:s={lw}x{lh}:r={FPS}:d={g.T},format=gray,geq=lum='{lum}',scale={W}:{H}:flags=bicubic{post},"
           f"format=gbrp,lutrgb={lut},format=yuv420p")


def ph(g, k, p=0):
    """Phase that completes k whole periods per loop (geq variable T is the time in seconds)."""
    return f"(2*PI*{k}*T/{g.T}+{p})"


def pulse(g, kind, size, color, alpha, xt, yt, t0, life, fin=.35, fout=.5):
    """A sprite that fades in and out once inside [t0, t0+life]; xt/yt are position expressions in t."""
    lab = g.sprite(kind, size, None, color, alpha, 0.0, fade=(t0, life, fin, fout))
    g.overlay(lab, xt, yt, f"between(t,{t0:.3f},{t0 + life:.3f})")


def grain(g, lw, lh, level, gain, seed, rate=12, floor=12):
    """Temporal noise at half the frame rate (each noise frame is held for two), scaled up; keeps the grain visible and the file small."""
    g.base(f"color=c=black:s={lw}x{lh}:r={rate}:d={g.T},format=gray,noise=alls={level}:allf=t+u:all_seed={seed},"
           f"lut=y='clip((val-{floor})*{gain},0,175)',scale={W}:{H}:flags=bicubic,fps={FPS},format=gray,format=yuv420p")


def eff_grano_fino(g):
    grain(g, 180, 320, 70, 3.2, 31, rate=8, floor=4)


def eff_grano_grueso(g):
    grain(g, 120, 214, 100, 3.0, 41, rate=8, floor=8)
    boxes(g, 14, (1, 3), (200, 900), ["white"], (.25, .5), (.08, .2))


def eff_pelicula_vieja(g):
    ps = lambda k, p: ph(g, k, p)
    flick = f"(.62+.16*sin({ps(7, 0)})+.12*sin({ps(13, 1.3)})+.1*sin({ps(29, 2.1)}))"
    vig = "pow(clip(hypot((X/W-.5)*1.0,(Y/H-.5)*.62)*1.75,0,1),2.2)"
    lum = f"({vig}*{flick}*.95+.07*{flick})"
    lowres_base(g, f"255*clip({lum},0,1)", f"255*clip({lum}*.74,0,1)", f"255*clip({lum}*.42,0,1)", post=",gblur=sigma=3")
    boxes(g, 22, (1, 3), (200, 900), ["white", "0xFFE9B0"], (.35, .7), (.06, .2))
    drift(g, "dot", 40, (3, 9), "dust", move=(0, 2), alpha=(.5, 1), blink=.15)


def eff_destello_lente(g):
    px, py = "((X/W-.5)*.5625)", "(Y/H-.5)"
    sx, sy = f"(.3*sin({ph(g, 1, 0)}))", f"(.16*sin({ph(g, 1, 1.4)})-.12)"
    d = f"hypot({px}-{sx},{py}-{sy})"
    core = f"exp(-pow({d},2)/.0016)"
    halo = f"exp(-{d}/.13)*.55"
    streak = f"exp(-abs({py}-{sy})*55)*exp(-abs({px}-{sx})*4.2)*.9"
    ghosts = []
    for k, rad, w in ((-.55, .075, 45), (-1.1, .12, 38), (.7, .05, 55)):
        gd = f"hypot({px}-({k})*{sx},{py}-({k})*{sy})"
        ghosts.append(f"exp(-pow(({gd}-{rad})*{w},2))*.55")
    g1, g2, g3 = ghosts
    r = f"({core}+{halo}+{streak}+{g1}*.9+{g3}*.4)"
    gg = f"({core}+{halo}*.85+{streak}*.8+{g2}*.7+{g3}*.9)"
    b = f"({core}+{halo}*.6+{streak}*.65+{g1}*.4+{g2}*1.0+{g3}*.5)"
    lowres_base(g, f"255*clip({r},0,1)", f"255*clip({gg},0,1)", f"255*clip({b},0,1)", lw=120, lh=214, post=",gblur=sigma=1.5")


def leak(g, tints, seed_ph):
    ps = lambda k, p: ph(g, k, p)
    blob = lambda cx, cy, r: f"exp(-(pow(X/W-({cx}),2)+pow((Y/H-({cy}))*.56,2))/{r})"
    b1 = f"(.6+.4*sin({ps(1, seed_ph)}))*{blob(f'.02+.1*sin({ps(1, seed_ph + 1)})', f'.3+.22*sin({ps(1, seed_ph + 2)})', .09)}"
    b2 = f"(.6+.4*sin({ps(1, seed_ph + 2.5)}))*{blob(f'.98-.1*sin({ps(1, seed_ph + .5)})', f'.72+.16*sin({ps(1, seed_ph + 3.3)})', .1)}"
    b3 = f"(.55+.45*sin({ps(2, seed_ph + 1.3)}))*{blob(f'.5+.35*sin({ps(1, seed_ph + 4.1)})', f'1.0-.08*sin({ps(1, seed_ph + 5)})', .07)}"
    band = f"exp(-pow(((X/W-.5)*.6+(Y/H-.5)*.55-.45*sin({ps(1, seed_ph + 1.9)})),2)/.012)*.5"
    chans = []
    for i in range(3):
        c1, c2, c3, c4 = (t[i] for t in tints)
        chans.append(f"255*clip({b1}*{c1}+{b2}*{c2}+{b3}*{c3}+{band}*{c4},0,1)")
    lowres_base(g, *chans, post=",gblur=sigma=5")


def eff_luz_calida(g):
    leak(g, [(1, .55, .1), (1, .78, .3), (.95, .28, .2), (1, .72, .35)], .6)


def eff_luz_fria(g):
    leak(g, [(.2, .6, 1), (.5, .35, 1), (.1, .9, .95), (.55, .8, 1)], 2.1)


def eff_llamas(g):
    ps = lambda k, p: ph(g, k, p)
    n = (f"(sin(X*.62+Y*.11+{ps(3, 0)}+1.5*sin(Y*.07+{ps(1, 1)}))+sin(X*.27-Y*.17+{ps(2, 1.7)})"
         f"+.5*sin(X*1.3+Y*.09+{ps(5, 3)}))/2.5")
    lum = f"255*clip(clip((Y/H-.5)*2.4,0,1)*1.25+{n}*.5*clip((Y/H-.42)*3,0,1)-.12,0,1)"
    mono_base(g, lum, lut="r='clip(val*2.1,0,255)':g='clip(val*2.1-160,0,255)*.85':b='clip(val*2.1-420,0,255)*.5'",
              lw=120, lh=213, post=",gblur=sigma=1.2")
    fall(g, "glow", 22, (6, 16), (2, 3), "ember", sway=(20, 60), alpha=(.6, 1), up=True)
    fall(g, "dot", 28, (3, 6), (3, 4), "ember", sway=(12, 40), alpha=(.7, 1), up=True)


def bolt(g, flashes, x0, seed_hint):
    """A jagged bolt from the top of the frame, drawn as rotated rectangles, visible only inside the given time windows."""
    rng, x, y, pts = g.rng, x0, -20.0, []
    while y < H * .78:
        nx, ny = x + rng.uniform(-60, 60), y + rng.uniform(45, 85)
        pts.append((x, y, nx, ny))
        if rng.random() < .22:                                   # a short side branch
            bx, by, bd = nx, ny, rng.choice([-1, 1])
            for _ in range(rng.randint(2, 4)):
                bnx, bny = bx + bd * rng.uniform(25, 55), by + rng.uniform(30, 55)
                pts.append((bx, by, bnx, bny))
                bx, by = bnx, bny
        x, y = nx, ny
    for glow, width, alpha, col in ((True, 13, .32, (150, 190, 255)), (False, 3, 1.0, (255, 255, 255))):
        for x1, y1, x2, y2 in pts:
            ln = math.hypot(x2 - x1, y2 - y1) + 2
            ang = -math.atan2(x2 - x1, y2 - y1)
            lab = g.sprite("rect", width, ln, col, alpha, ang)
            rw, rh = abs(width * math.cos(ang)) + abs(ln * math.sin(ang)), abs(width * math.sin(ang)) + abs(ln * math.cos(ang))
            en = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in flashes)
            g.overlay(lab, f"{(x1 + x2) / 2 - rw / 2:.1f}", f"{(y1 + y2) / 2 - rh / 2:.1f}", en)


def eff_relampago(g):
    times = [.7, .95, 3.4, 3.58, 3.75]
    env = "+".join(f"gte(T,{t})*exp(-(T-{t})*7.5)*{a}" for t, a in zip(times, (.75, 1, .8, .55, .9)))
    sky = "(.3+.7*(1-.8*Y/H))"
    lowres_base(g, f"255*clip(({env})*{sky}*.78,0,1)", f"255*clip(({env})*{sky}*.84,0,1)", f"255*clip(({env})*{sky}*1.0,0,1)",
                lw=60, lh=107, post=",gblur=sigma=3")
    bolt(g, [(.7, .84), (.95, 1.06)], W * .42, 1)
    bolt(g, [(3.4, 3.5), (3.58, 3.68), (3.75, 3.9)], W * .64, 2)
    g.windows += [(.7, 1.05), (3.4, 3.9)]


def eff_hiperespacio(g):
    nb = 140
    ex = (f"st(1,(atan2(Y-H/2,X-W/2)/(2*PI)+.5)*{nb});st(2,floor(ld(1)));st(3,mod(abs(sin(ld(2)*12.9898)*43758.5453),1));"
          f"st(4,mod(abs(sin(ld(2)*78.233+1.7)*12345.678),1));st(5,hypot(X-W/2,Y-H/2));st(6,ld(5)/hypot(W/2,H/2));"
          f"st(7,mod(ld(3)+(1+floor(ld(4)*3))*T/{g.T},1));"
          f"255*clip(clip(1-abs(ld(1)-ld(2)-.5)*(ld(5)*2*PI/{nb})/(.5+ld(6)*1.7),0,1)*gt(ld(7),ld(6))"
          f"*pow(clip(1-(ld(7)-ld(6))/(.06+ld(7)*.55),0,1),1.5)*clip(.2+ld(6)*1.6,0,1)*gt(ld(4),.18)*1.3"
          f"+exp(-pow(ld(5)/42,2))*(.45+.15*sin({ph(g, 4, 0)})),0,1)")
    mono_base(g, ex, lut="r='val*.82':g='val*.92':b='val'", lw=360, lh=640)


def eff_luciernagas(g):
    g.black()
    for i in range(24):
        x0, y0 = g.rng.uniform(40, W - 40), g.rng.uniform(80, H - 80)
        ax, ay = g.rng.uniform(30, 110), g.rng.uniform(30, 110)
        p1, p2 = g.rng.random(), g.rng.random()
        xt = f"{x0:.1f}+{ax:.1f}*sin(2*PI*(t/{g.T}+{p1:.3f}))"
        yt = f"{y0:.1f}+{ay:.1f}*sin(2*PI*(2*t/{g.T}+{p2:.3f}))"
        col = colour(g.rng, "firefly")
        size = g.rng.uniform(26, 56)
        for _ in range(g.rng.choice([1, 2])):
            life = g.rng.uniform(1.4, 2.6)
            t0 = g.rng.uniform(0, g.T - life)
            pulse(g, "glow", size, col, .9, xt, yt, t0, life)
            pulse(g, "dot", size * .22, (255, 255, 235), 1.0, f"({xt})+{size * .39:.1f}", f"({yt})+{size * .39:.1f}", t0, life)
            g.windows.append((t0, t0 + life))


def eff_hojas(g):
    g.black()
    fall(g, "leaf", 22, (26, 46), (1, 2), "autumn", sway=(30, 90), alpha=(.8, 1), aspect=2.0, tilt=True)
    fall(g, "leaf", 14, (14, 24), 2, "autumn", sway=(20, 60), alpha=(.7, 1), aspect=2.0, tilt=True)


def eff_petalos(g):
    g.black()
    fall(g, "petal", 26, (16, 30), (1, 2), "petal", sway=(30, 80), alpha=(.75, 1), aspect=1.5, tilt=True)
    fall(g, "petal", 16, (9, 15), 2, "petal", sway=(20, 55), alpha=(.65, 1), aspect=1.5, tilt=True)
    fall(g, "glow", 8, (30, 60), 1, "petal", sway=(20, 40), alpha=(.12, .22))


def eff_monedas(g):
    g.black()
    for asp, n in ((1, 16), (.62, 14), (.3, 10)):
        fall(g, "coin", n, (24, 44), (2, 3), "coin", sway=(10, 34), alpha=(.85, 1), aspect=asp)
    drift(g, "star", 22, (12, 30), "star", move=(4, 10), alpha=(.6, 1), blink=.4)


def eff_rejilla_neon(g):
    hy = .5
    pre = (f"st(1,Y/H);st(2,ld(1)-{hy});st(3,max(ld(2),.015));st(4,(X/W-.5)*1.15/ld(3));st(5,.07/ld(3)+4*T/{g.T});"
           f"st(6,abs(mod(ld(4)*5+.5,1)-.5));st(7,abs(mod(ld(5)+.5,1)-.5));"
           f"st(8,max(clip(1-ld(6)/max(.07,1.5*.0229/ld(3)),0,1),clip(1-ld(7)/max(.07,1.5*.07/ld(3)/ld(3)/H),0,1))"
           f"*clip((ld(2)-.02)*18,0,1)*gt(ld(2),0));"
           f"st(9,exp(-abs(ld(2))*20)*.6);"
           f"st(10,hypot((X/W-.5)*.5625,ld(1)-({hy}-.15)));"
           f"st(11,clip((.17-ld(10))*60,0,1)*lt(ld(2),0)*(1-gt(ld(1),{hy}-.17+.1)*lt(mod(ld(1)*38,1),.5*clip((ld(1)-{hy}+.17)*9,0,1))));")
    r = pre + "255*clip(ld(8)*1.0+ld(9)*1.0+ld(11)*1.0,0,1)"
    gg = pre + "255*clip(ld(8)*.22+ld(9)*.3+ld(11)*clip(.95-(ld(1)-.33)*3.4,0,1),0,1)"
    b = pre + "255*clip(ld(8)*.95+ld(9)*.65+ld(11)*clip(.15+(ld(1)-.33)*2.2,0,1),0,1)"
    lowres_base(g, r, gg, b, lw=270, lh=480, post=",gblur=sigma=.7")


def eff_escaner_crt(g):
    fl = f"(.86+.08*sin({ph(g, 11, 0)})+.06*sin({ph(g, 23, 1)}))"
    rows = "pow(.5+.5*sin(Y*PI/2),2)"
    band = f"pow(clip(1-abs(Y/H-mod(T/{g.T},1))*6,0,1),2)*.55"
    base = f"(({rows}*.3+{band}*1.2)*{fl})"
    mk = lambda lo, hi: f"(.45+.55*between(mod(X,3),{lo},{hi}))"
    r, gg, b = (f"255*clip({base}*{mk(lo, hi)}*{k},0,1)" for (lo, hi), k in (((0, .99), .8), ((1, 1.99), 1.0), ((2, 2.99), .85)))
    lowres_base(g, r, gg, b, lw=360, lh=1280, post="")
    g.add("noise=alls=5:allf=t+u:all_seed=61")


def eff_prisma(g):
    ps = lambda k, p: ph(g, k, p)
    pos = f"((X/W-.5)*.62+(Y/H-.5)*.5-.3*sin({ps(1, 0)}))"
    pos2 = f"((X/W-.5)*.55-(Y/H-.5)*.62+.34*sin({ps(1, 2.4)}))"
    env = lambda p, w: f"exp(-pow({p}/{w},2))"
    core = f"({env(pos, .02)}*.8+{env(pos2, .018)}*.5)"
    bandp = f"{env(pos, .16)}"
    bandq = f"{env(pos2, .13)}*.7"
    cols = [f"(.5+.5*sin(({pos})*38+{o}))*{bandp}+(.5+.5*sin(({pos2})*38+{o}+1))*{bandq}" for o in (0, 2.1, 4.2)]
    chans = [f"255*clip({c}*.85+{core},0,1)" for c in cols]
    lowres_base(g, *chans, lw=100, lh=178, post=",gblur=sigma=2")


def eff_agua_caustica(g):
    ps = lambda k, p: ph(g, k, p)
    w1 = f"sin(X*.21+Y*.13+{ps(1, 0)}+1.4*sin(Y*.09+{ps(1, 1)}))"
    w2 = f"sin(-X*.17+Y*.25+{ps(1, 2)}+1.2*sin(X*.07+{ps(2, 0)}))"
    w3 = f"sin(X*.31-Y*.11+{ps(2, 3.1)})"
    v1 = f"pow(clip(1-abs({w1}+{w2}+{w3})*.85,0,1),2.6)"
    v2 = f"pow(clip(1-abs(sin(X*.43+{ps(1, 4)})+sin(Y*.39-{ps(1, 5)}+X*.12)+sin((X-Y)*.27+{ps(2, 1)}))*.9,0,1),3)*.55"
    lum = f"255*clip(({v1}+{v2})*(.5+.5*Y/H)*.95,0,1)"
    mono_base(g, lum, lut="r='val*.55':g='val*.92':b='val'", lw=170, lh=302, post=",gblur=sigma=1")


def eff_polvo_sol(g):
    ps = lambda k, p: ph(g, k, p)
    pos = f"((X/W-.5)*.7+(Y/H-.45)*.62-.05*sin({ps(1, 0)}))"
    beam = f"exp(-pow({pos}/.17,2))*(.55+.2*sin({ps(2, 1)}))*clip(1.1-Y/H*.75,0,1)"
    lowres_base(g, f"255*clip({beam}*.95,0,1)", f"255*clip({beam}*.8,0,1)", f"255*clip({beam}*.52,0,1)", post=",gblur=sigma=4")
    for _ in range(70):
        y0 = g.rng.uniform(0, H * .95)
        x0 = W * (.85 - .6 * y0 / H) + g.rng.uniform(-150, 150)
        size = g.rng.uniform(5, 15) if g.rng.random() < .75 else g.rng.uniform(16, 28)
        ax, ay = g.rng.uniform(8, 36), g.rng.uniform(15, 50)
        p1, p2 = g.rng.random(), g.rng.random()
        xt = f"{x0:.1f}+{ax:.1f}*sin(2*PI*(t/{g.T}+{p1:.3f}))"
        yt = f"{y0:.1f}+{ay:.1f}*sin(2*PI*(t/{g.T}+{p2:.3f}))"
        life = g.rng.uniform(1.6, 3.2)
        t0 = g.rng.uniform(0, g.T - life)
        pulse(g, "glow" if size > 15 else "dot", size, colour(g.rng, "dust"), g.rng.uniform(.5, 1), xt, yt, t0, life, .5, .6)


def eff_brillo_explosion(g):
    g.black()
    for t0, cx, cy in ((.3, W * .5, H * .42), (2.45, W * .3, H * .6), (4.4, W * .7, H * .35)):
        life = 1.6
        pulse(g, "glow", 340, (255, 240, 200), .85, f"{cx - 170:.0f}", f"{cy - 170:.0f}", t0, .55, .06, .5)
        for _ in range(34):
            ang, speed = g.rng.uniform(0, 2 * math.pi), g.rng.uniform(220, 700)
            k, size = 2.4, g.rng.uniform(18, 50)
            vx, vy = math.cos(ang) * speed / k, math.sin(ang) * speed / k
            s = f"(t-{t0})"
            xt = f"{cx - size / 2:.1f}+{vx:.1f}*(1-exp(-{k}*{s}))"
            yt = f"{cy - size / 2:.1f}+{vy:.1f}*(1-exp(-{k}*{s}))+95*{s}*{s}"
            pulse(g, "star", size, colour(g.rng, "glitter"), 1.0, xt, yt, t0, life * g.rng.uniform(.7, 1.0), .08, .7)
        g.windows.append((t0 + .1, t0 + .9))


def eff_anillos_humo(g):
    parts = []
    for i in range(3):
        q = f"mod(T/{g.T}+{i}/3,1)"
        radius = f"({q}*hypot(W/2,H/2)*.98)"
        width = f"((.03+.08*{q})*hypot(W/2,H/2))"
        mod = f"(.62+.38*sin(atan2(Y-H*.45,X-W/2)*5+{ph(g, 1, i * 2.1)}+{q}*6))"
        parts.append(f"exp(-pow((hypot(X-W/2,Y-H*.45)-{radius})/{width},2))*pow(1-{q},1.3)*clip({q}*9,0,1)*{mod}")
    lum = f"255*clip(({'+'.join(parts)})*.95,0,1)"
    mono_base(g, lum, lut="r='val*.9':g='val*.95':b='val'", lw=135, lh=240, post=",gblur=sigma=3")


def eff_lluvia_digital(g):
    g.black()
    fall(g, "streak", 46, (6, 10), (2, 3), "matrix", sway=(0, .5), alpha=(.7, 1), aspect=26)
    fall(g, "streak", 30, (4, 7), (3, 4), "matrix", sway=(0, .5), alpha=(.55, .9), aspect=38)
    fall(g, "rect", 24, (7, 13), (2, 3), "matrix", sway=(0, .5), alpha=(.7, 1), aspect=1.3)
    boxes(g, 50, (8, 15), (10, 18), ["0x39FF14", "0x00FF66", "white"], (.4, .9), (.08, .25))


def eff_latido(g):
    m = "mod(T,1)"
    env = f"(exp(-pow(({m}-.08)/.06,2))+.7*exp(-pow(({m}-.3)/.07,2)))"
    edge = "pow(clip(hypot((X/W-.5)*1.15,(Y/H-.5)*.78)*1.95,0,1),2.3)"
    lum = f"255*clip({edge}*(.1+.9*{env})+.06*{env},0,1)"
    mono_base(g, lum, lut="r='val':g='val*.07':b='val*.13'", lw=90, lh=160, post=",gblur=sigma=3")
    g.windows.append((.2, .4))


# id -> label, category, builder, seed
EFFECTS_2 = {
    "nieve": {"label": "Nieve", "category": "Clima", "build": eff_nieve},
    "lluvia": {"label": "Lluvia", "category": "Clima", "build": eff_lluvia},
    "humo": {"label": "Humo y niebla", "category": "Clima", "build": eff_humo},
    "bokeh": {"label": "Destellos bokeh", "category": "Luz", "build": eff_bokeh},
    "luz-pelicula": {"label": "Luces de película", "category": "Luz", "build": eff_luz_pelicula},
    "rayos": {"label": "Rayos de luz", "category": "Luz", "build": eff_rayos},
    "particulas": {"label": "Partículas brillantes", "category": "Luz", "build": eff_particulas},
    "polvo-rayas": {"label": "Polvo y rayas", "category": "Retro", "build": eff_polvo_rayas},
    "vhs": {"label": "Líneas VHS", "category": "Retro", "build": eff_vhs},
    "falla": {"label": "Falla digital", "category": "Falla", "build": eff_falla},
    "confeti": {"label": "Confeti", "category": "Partículas", "build": eff_confeti},
    "burbujas": {"label": "Burbujas", "category": "Partículas", "build": eff_burbujas},
    "corazones": {"label": "Corazones", "category": "Partículas", "build": eff_corazones},
    "brasas": {"label": "Fuego y brasas", "category": "Partículas", "build": eff_brasas},
    "estrellas": {"label": "Estrellas fugaces", "category": "Partículas", "build": eff_estrellas},
    "chispas": {"label": "Lluvia de chispas", "category": "Partículas", "build": eff_chispas},
}

# packs-3: 22 more effects, each with its own look; "seconds" overrides the 5 s loop, "focus" is where the preview crop sits (0 top, 1 bottom)
EFFECTS_3 = {
    "grano-fino": {"label": "Grano de película fino", "category": "Retro", "build": eff_grano_fino, "crf": 32},
    "grano-grueso": {"label": "Grano de película grueso", "category": "Retro", "build": eff_grano_grueso, "crf": 32},
    "pelicula-vieja": {"label": "Película vieja parpadeante", "category": "Retro", "build": eff_pelicula_vieja},
    "destello-lente": {"label": "Destello de lente", "category": "Luz", "build": eff_destello_lente},
    "luz-calida": {"label": "Fuga de luz cálida", "category": "Luz", "build": eff_luz_calida},
    "luz-fria": {"label": "Fuga de luz fría", "category": "Luz", "build": eff_luz_fria},
    "llamas": {"label": "Llamas", "category": "Partículas", "build": eff_llamas, "focus": .85},
    "relampago": {"label": "Relámpagos", "category": "Clima", "build": eff_relampago, "seconds": 6, "focus": .25},
    "hiperespacio": {"label": "Hiperespacio", "category": "Luz", "build": eff_hiperespacio},
    "luciernagas": {"label": "Luciérnagas", "category": "Partículas", "build": eff_luciernagas},
    "hojas": {"label": "Hojas de otoño", "category": "Partículas", "build": eff_hojas},
    "petalos": {"label": "Pétalos al viento", "category": "Partículas", "build": eff_petalos},
    "monedas": {"label": "Lluvia de monedas", "category": "Partículas", "build": eff_monedas},
    "rejilla-neon": {"label": "Rejilla neón retro", "category": "Retro", "build": eff_rejilla_neon, "focus": .6},
    "escaner-crt": {"label": "Pantalla CRT", "category": "Retro", "build": eff_escaner_crt},
    "prisma": {"label": "Destello prisma", "category": "Luz", "build": eff_prisma},
    "agua-caustica": {"label": "Reflejos de agua", "category": "Clima", "build": eff_agua_caustica},
    "polvo-sol": {"label": "Polvo en rayo de sol", "category": "Luz", "build": eff_polvo_sol},
    "brillo-explosion": {"label": "Explosión de brillos", "category": "Partículas", "build": eff_brillo_explosion, "seconds": 6},
    "anillos-humo": {"label": "Anillos de humo", "category": "Clima", "build": eff_anillos_humo},
    "lluvia-digital": {"label": "Lluvia digital", "category": "Falla", "build": eff_lluvia_digital},
    "latido": {"label": "Latido de luz", "category": "Luz", "build": eff_latido, "seconds": 6},
}
EFFECTS = {**{k: {**v, "batch": "packs-2"} for k, v in EFFECTS_2.items()},
           **{k: {**v, "batch": "packs-3"} for k, v in EFFECTS_3.items()}}


# ---------- ffmpeg plumbing ----------
def ffmpeg_bin():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    try:
        from app.ffmpeg_utils import ffbin
        found = ffbin("ffmpeg")
    except Exception:
        found = None
    found = found or shutil.which("ffmpeg")
    if not found:
        raise SystemExit("ffmpeg was not found")
    return found


def run(args):
    done = subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-hide_banner", *args], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[:1500])


def make_sample(dest):
    """A synthetic evening landscape (gradient sky, sun, hills): the backdrop the Effects tab tiles are drawn over."""
    hills = "(.70+.05*sin(X/70+1)+.04*sin(X/23+2))"
    far = "(.80+.04*sin(X/50+4)+.03*sin(X/17))"
    sun = "exp(-(pow(X/W-.62,2)+pow(Y/H-.55,2))*60)"
    chan = lambda sky, hill, dark: f"clip(if(gt(Y/H,{far}),{dark},if(gt(Y/H,{hills}),{hill},{sky})),0,255)"
    expr = ":".join([f"r='{chan(f'255-130*Y/H+90*{sun}', '70+40*Y/H', 30)}'", f"g='{chan(f'170-110*Y/H+70*{sun}', '55+30*Y/H', 24)}'",
                     f"b='{chan(f'150-20*Y/H+10*{sun}', '80+20*Y/H', 44)}'"])
    run(["-f", "lavfi", "-i", "color=c=black:s=480x480:d=0.04,format=gbrp", "-vf", f"geq={expr},format=yuvj420p",
         "-frames:v", "1", "-q:v", "4", str(dest)])


def encode(script_file, out, seconds, crf=27):
    try:
        opts = ["-/filter_complex", str(script_file)]          # FFmpeg 7+; older builds only know -filter_complex_script
        run([*opts, "-map", "[out]", "-t", "0.04", "-f", "null", "-"])
    except RuntimeError:
        opts = ["-filter_complex_script", str(script_file)]
    run([*opts, "-map", "[out]", "-t", str(seconds), "-r", str(FPS), "-an",
         "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart",
         "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", str(out)])


def preview(mp4, sample, out, at, focus=.5):
    """Effect frame (full-width square) screen-blended over the sample image, shrunk until the JPEG fits the catalog limit."""
    frame = Path(out).with_suffix(".frame.png")
    run(["-ss", f"{at:.2f}", "-i", str(mp4), "-frames:v", "1", str(frame)])     # seek alone: a second input would skip the seek
    for q in range(4, 31, 2):
        run(["-i", str(frame), "-i", str(sample), "-filter_complex",
             f"[0:v]crop={W}:{W}:0:(ih-{W})*{focus},scale={PREVIEW_SIZE}:{PREVIEW_SIZE},format=gbrp[e];"
             f"[1:v]scale={PREVIEW_SIZE}:{PREVIEW_SIZE},format=gbrp[b];[b][e]blend=all_mode=screen,format=yuvj420p[o]",
             "-map", "[o]", "-frames:v", "1", "-q:v", str(q), "-map_metadata", "-1", str(out)])
        if Path(out).stat().st_size <= PREVIEW_MAX:
            frame.unlink(missing_ok=True)
            return
    raise RuntimeError("preview does not fit the size limit")


def zip_pack(zip_path, files):
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))     # fixed timestamp: same bytes on every rebuild
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, data)


def best_time(g):
    """Moment of the loop with most short-lived elements on screen (the preview of glitches and scratches); else 40%."""
    if not g.windows:
        return g.T * 0.4
    grid = [i * 0.1 for i in range(int(g.T * 10))]
    return max(grid, key=lambda t: sum(a <= t <= b for a, b in g.windows))


def build_effect(eid, out_dir, seconds=None, sample=None):
    """Build overlay-<eid>.zip in out_dir and return its catalog fields."""
    meta = EFFECTS[eid]
    seconds = seconds or meta.get("seconds", SECONDS)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    g = Graph(seconds, random.Random(f"clipforge-overlay-{eid}"))
    meta["build"](g)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "graph.txt").write_text(g.script(), encoding="utf-8")
        encode(tmp / "graph.txt", tmp / f"{eid}.mp4", seconds, meta.get("crf", 27))
        if sample is None:
            sample = tmp / "sample.jpg"
            make_sample(sample)
        preview(tmp / f"{eid}.mp4", sample, tmp / f"{eid}.jpg", best_time(g), meta.get("focus", .5))
        zip_path = out_dir / f"overlay-{eid}.zip"
        zip_pack(zip_path, [(f"{eid}.mp4", (tmp / f"{eid}.mp4").read_bytes()), (f"{eid}.jpg", (tmp / f"{eid}.jpg").read_bytes()),
                            ("LICENSE.txt", LICENSE.encode("utf-8"))])
        jpg = (tmp / f"{eid}.jpg").read_bytes()
    data = zip_path.read_bytes()
    return {"id": f"overlay-{eid}", "kind": "overlay", "label": meta["label"], "category": meta["category"], "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "url": f"{release_url(meta['batch'])}/overlay-{eid}.zip", "license": "CC0 1.0",
            "attribution": "ClipForge", "items_preview": [], "preview": "data:image/jpeg;base64," + base64.b64encode(jpg).decode(),
            "zip": str(zip_path)}


def main(argv):
    if argv[:1] == ["--sample"]:
        make_sample(argv[1])
        print("wrote", argv[1])
        return
    tag = DEFAULT_TAG
    if argv[:1] == ["--tag"]:
        tag, argv = argv[1], argv[2:]
        if tag not in TAGS:
            raise SystemExit(f"unknown tag {tag!r}; use one of {', '.join(TAGS)}")
    if not argv:
        raise SystemExit(__doc__)
    out = Path(argv[0])
    ids = argv[1:] or [e for e, m in EFFECTS.items() if m["batch"] == tag]
    entries = []
    for eid in ids:
        info = build_effect(eid, out)
        print(f"{info['id']}: {info['size_bytes']} bytes, preview {len(info['preview'])} chars", file=sys.stderr)
        entries.append({k: v for k, v in info.items() if k != "zip"})
    (out / "catalog_entries.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([{k: e[k] for k in ("id", "size_bytes", "sha256")} for e in entries], indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
