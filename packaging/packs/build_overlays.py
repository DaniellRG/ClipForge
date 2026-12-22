"""Build the downloadable overlay-effect packs procedurally with FFmpeg only (no downloads; our own CC0 content).

Usage:
    python packaging/packs/build_overlays.py <out_dir> [effect-id ...]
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
TAG = "packs-2"
RELEASE = f"https://github.com/DaniellRG/ClipForge/releases/download/{TAG}"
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

    def sprite(self, kind, size_w, size_h=None, color=(255, 255, 255), alpha=1.0, angle=0.0):
        """One looping RGBA sprite stream; returns its label. Scaling, tint and rotation are applied once, before the loop."""
        w, h, a = SPRITES[kind]
        size_h = size_h or (size_w if w == h else max(2, round(size_w * h / w)))
        label = f"s{self.n}"
        self.n += 1
        chain = (f"color=c=black:s={w}x{h}:r={FPS}:d=0.04,format=gbrap,geq=r=255:g=255:b=255:a='{a}',"
                 f"format=rgba,scale={int(size_w)}:{int(size_h)}:flags=bicubic")
        if angle:
            chain += f",rotate={angle:.4f}:ow=rotw({angle:.4f}):oh=roth({angle:.4f}):c=black@0"
        r, g, b = color
        chain += f",colorchannelmixer=rr={r / 255:.3f}:gg={g / 255:.3f}:bb={b / 255:.3f}:aa={alpha:.3f},loop=loop=-1:size=1[{label}]"
        self.parts.append(chain)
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


# id -> label, category, builder, seed
EFFECTS = {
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


def encode(script_file, out, seconds):
    try:
        opts = ["-/filter_complex", str(script_file)]          # FFmpeg 7+; older builds only know -filter_complex_script
        run([*opts, "-map", "[out]", "-t", "0.04", "-f", "null", "-"])
    except RuntimeError:
        opts = ["-filter_complex_script", str(script_file)]
    run([*opts, "-map", "[out]", "-t", str(seconds), "-r", str(FPS), "-an",
         "-c:v", "libx264", "-preset", "slow", "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
         "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:v", "+bitexact", str(out)])


def preview(mp4, sample, out, at):
    """Effect frame (full-width square) screen-blended over the sample image, shrunk until the JPEG fits the catalog limit."""
    frame = Path(out).with_suffix(".frame.png")
    run(["-ss", f"{at:.2f}", "-i", str(mp4), "-frames:v", "1", str(frame)])     # seek alone: a second input would skip the seek
    for q in range(4, 31, 2):
        run(["-i", str(frame), "-i", str(sample), "-filter_complex",
             f"[0:v]crop={W}:{W}:0:(ih-{W})/2,scale={PREVIEW_SIZE}:{PREVIEW_SIZE},format=gbrp[e];"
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


def build_effect(eid, out_dir, seconds=SECONDS, sample=None):
    """Build overlay-<eid>.zip in out_dir and return its catalog fields."""
    meta = EFFECTS[eid]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    g = Graph(seconds, random.Random(f"clipforge-overlay-{eid}"))
    meta["build"](g)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "graph.txt").write_text(g.script(), encoding="utf-8")
        encode(tmp / "graph.txt", tmp / f"{eid}.mp4", seconds)
        if sample is None:
            sample = tmp / "sample.jpg"
            make_sample(sample)
        preview(tmp / f"{eid}.mp4", sample, tmp / f"{eid}.jpg", best_time(g))
        zip_path = out_dir / f"overlay-{eid}.zip"
        zip_pack(zip_path, [(f"{eid}.mp4", (tmp / f"{eid}.mp4").read_bytes()), (f"{eid}.jpg", (tmp / f"{eid}.jpg").read_bytes()),
                            ("LICENSE.txt", LICENSE.encode("utf-8"))])
        jpg = (tmp / f"{eid}.jpg").read_bytes()
    data = zip_path.read_bytes()
    return {"id": f"overlay-{eid}", "kind": "overlay", "label": meta["label"], "category": meta["category"], "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "url": f"{RELEASE}/overlay-{eid}.zip", "license": "CC0 1.0",
            "attribution": "ClipForge", "items_preview": [], "preview": "data:image/jpeg;base64," + base64.b64encode(jpg).decode(),
            "zip": str(zip_path)}


def main(argv):
    if argv[:1] == ["--sample"]:
        make_sample(argv[1])
        print("wrote", argv[1])
        return
    if not argv:
        raise SystemExit(__doc__)
    out = Path(argv[0])
    ids = argv[1:] or list(EFFECTS)
    entries = []
    for eid in ids:
        info = build_effect(eid, out)
        print(f"{info['id']}: {info['size_bytes']} bytes, preview {len(info['preview'])} chars", file=sys.stderr)
        entries.append({k: v for k, v in info.items() if k != "zip"})
    (out / "catalog_entries.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps([{k: e[k] for k in ("id", "size_bytes", "sha256")} for e in entries], indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
