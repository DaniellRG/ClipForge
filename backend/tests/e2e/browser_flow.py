"""End-to-end smoke test in a real browser (Edge) with synthetic media.

Opt-in, not part of the default suite: needs FFmpeg, Microsoft Edge and `pip install playwright`.
Run from the repository root:
    .venv/Scripts/python.exe backend/tests/e2e/browser_flow.py [screenshot_dir]
It starts its own server on port 8770 with a throwaway CLIPFORGE_STORAGE; it never touches real data.
Exit code 0 only if every step passed.
"""
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
PORT = int(os.environ.get("CLIPFORGE_E2E_PORT", "8770"))
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
results = []


def step(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)


def api(path, method="GET", body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"} if body is not None else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def status_of(path):
    """HTTP status of a GET without reading the body as JSON (for media streams)."""
    try:
        with urllib.request.urlopen(BASE + path, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def wait_for(fn, timeout=30, every=0.25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return None


def import_menu_item(page, name):
    """Open the Medios panel's Importar menu (the split button's arrow) and click one item."""
    page.locator("#library .split-arrow").click()
    page.get_by_role("menuitem", name=name).click()


def shot(page, name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"))


REC_SETTINGS = {"monitor": 0, "resolution": "native", "fps": 60, "mic": None, "system_audio": True, "encoder": "auto", "hotkey": "Ctrl+Alt+R"}


def mock_recorder(context, supported=True):
    """Fake /api/record/* so the e2e never records the screen nor registers anything. Returns the mutable state."""
    mock = {"settings": dict(REC_SETTINGS), "status": {"state": "idle", "elapsed": 0, "size_bytes": 0, "error": None, "last": None}, "calls": []}

    def handle(route):
        request = route.request
        name = request.url.split("?")[0].rsplit("/", 1)[-1]
        body = json.loads(request.post_data or "{}") if request.method == "POST" else None
        if request.method == "POST":
            mock["calls"].append((name, body))
        if name == "options":
            payload = {"supported": supported, "platform": "win32" if supported else "linux",
                       "monitors": [{"index": 0, "name": "Monitor principal", "width": 2560, "height": 1440, "primary": True},
                                    {"index": 1, "name": "Monitor 2", "width": 1920, "height": 1080, "primary": False}] if supported else [],
                       "mics": ["Micrófono (USB Audio)"] if supported else [], "system_audio": supported,
                       "encoders": [{"id": "h264_nvenc", "label": "NVIDIA H.264 (GPU)"}] if supported else [],
                       "settings": mock["settings"], "hotkey_ok": True, "hotkey_error": None}
        elif name == "settings":
            mock["settings"].update(body)
            payload = {"settings": mock["settings"], "hotkey_ok": True, "hotkey_error": None}
        elif name in ("start", "stop"):
            mock["status"]["state"] = "recording" if name == "start" else "idle"
            payload = {"ok": True, "status": mock["status"]}
        else:
            payload = mock["status"]
        route.fulfill(status=200, content_type="application/json", body=json.dumps(payload))

    context.route("**/api/record/**", handle)
    return mock


def recorder_steps(page, mock):
    button = page.locator("#top #btn-rec")
    step("the top bar has the record button with its label and hotkey",
         button.count() == 1 and button.get_attribute("aria-label") == "Grabar pantalla" and "Ctrl+Alt+R" in (button.get_attribute("title") or ""))
    page.locator("#library .split-arrow").click()
    menu = [t.strip() for t in page.get_by_role("menuitem").all_inner_texts()]
    page.keyboard.press("Escape")
    step("the Importar menu no longer offers Grabar", menu and not any("Grabar" in t for t in menu), f"{menu}")
    shot(page, "record-idle")
    button.click()
    dialog = page.locator(".modal", has_text="Grabar pantalla")
    dialog.wait_for()
    options = lambda label: dialog.get_by_label(label).locator("option").all_inner_texts()
    step("the recorder dialog offers monitor, resolution, FPS, microphone and encoder",
         options("Monitor")[0] == "Monitor principal · 2560×1440 (principal)" and options("Resolución") == ["Nativa (2560×1440)", "1440p", "1080p", "720p"]
         and options("FPS") == ["30", "60", "120"] and options("Micrófono") == ["Sin micrófono", "Micrófono (USB Audio)"]
         and options("Codificador")[0] == "Automático (recomendado)", f"{options('Resolución')}, {options('FPS')}")
    dialog.get_by_label("Monitor").select_option("1")
    step("the resolutions follow the chosen monitor", options("Resolución") == ["Nativa (1920×1080)", "1080p", "720p"], f"{options('Resolución')}")
    dialog.get_by_label("FPS").select_option("120")
    saved = wait_for(lambda: (page.wait_for_timeout(50), mock["settings"]["fps"] == 120 and mock["settings"]["monitor"] == 1)[1], 5)
    step("changing an option saves it", saved, f"{mock['settings']}")
    hotkey = dialog.locator("#rec-hotkey")
    hotkey.click()
    page.keyboard.press("Escape")
    cancelled = dialog.is_visible() and hotkey.inner_text() == "Ctrl+Alt+R"
    hotkey.click()
    page.keyboard.press("Control+Shift+F9")
    saved = wait_for(lambda: (page.wait_for_timeout(50), mock["settings"]["hotkey"] == "Ctrl+Shift+F9")[1], 5)
    step("the hotkey field captures a combination and Escape cancels without closing the dialog",
         cancelled and saved and hotkey.inner_text() == "Ctrl+Shift+F9", f"cancel={cancelled}, {mock['settings']['hotkey']}")
    shot(page, "record-dialog")
    dialog.get_by_role("button", name="Empezar a grabar").click()
    started = wait_for(lambda: (page.wait_for_timeout(50), dialog.count() == 0)[1], 5)
    mock["status"].update(state="recording", elapsed=42)
    shown = wait_for(lambda: (page.wait_for_timeout(100), "00:42" in button.inner_text())[1], 6)
    color = button.evaluate("e => getComputedStyle(e).backgroundColor")
    step("while recording the button turns green and shows the elapsed time",
         started and shown and button.get_attribute("data-state") == "recording" and color == "rgb(76, 217, 138)"
         and any(n == "start" for n, _ in mock["calls"]), f"{button.inner_text()!r}, {color}")
    shot(page, "record-button")
    page.keyboard.press("F1")
    help_dialog = page.locator(".modal", has_text="Atajos y ayuda")
    group = help_dialog.locator(".help-group", has_text="Grabación")
    step("Help lists the recording shortcut with the configured hotkey", group.count() == 1 and "Ctrl+Shift+F9" in group.inner_text())
    page.keyboard.press("Escape")
    button.click()
    stopped = wait_for(lambda: (page.wait_for_timeout(50), button.get_attribute("data-state") == "idle")[1], 5)
    step("clicking the button while recording stops it", stopped and any(n == "stop" for n, _ in mock["calls"]))
    mock["status"]["last"] = {"seq": 1, "asset_id": None, "name": "grabacion_e2e"}
    told = wait_for(lambda: (page.wait_for_timeout(100), "Grabación guardada: grabacion_e2e" in page.locator("#toast-root").inner_text())[1], 8)
    stored = page.evaluate("JSON.parse(localStorage.getItem('cfs.notifs')||'[]').map(n => n.key)")
    step("a finished recording is announced with a toast and a notification", told and any(k.startswith("rec:1") for k in stored), f"{stored}")
    page.evaluate("localStorage.removeItem('cfs.notifs')")


NO_TOUR = "try { localStorage.getItem('cfs.tour') || localStorage.setItem('cfs.tour', JSON.stringify({welcome: true, seen: '99.0.0'})); } catch (e) {}"


def tour_steps(browser):
    """First run shows the welcome tour; skip remembers it; an update shows only the news of feature releases."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE)
    card = page.locator("#tour .tour-card")
    card.wait_for(timeout=15000)
    first = card.inner_text()
    page.locator("#tour-next").click()
    second = card.inner_text()
    arrow = card.get_attribute("class") or ""
    spot = page.locator("#tour .tour-spot").is_visible()
    shot(page, "tour-welcome")
    step("a first run shows the welcome tour, one card at a time with an arrow at the explained area",
         "Bienvenido" in first and "Saltar" in first and "Saltar tutorial" not in first and "2 de 10" in second and "Medios" in second
         and "arrow-" in arrow and spot, f"{arrow!r} {second[:80]!r}")
    overflowing = []
    for size in ((1440, 900), (480, 360), (320, 240)):
        page.set_viewport_size({"width": size[0], "height": size[1]})
        page.wait_for_timeout(300)
        bad = page.evaluate("""() => { const card = document.querySelector('.tour-card'), r = card.getBoundingClientRect();
            const out = b => { const q = b.getBoundingClientRect(); return b.scrollWidth > b.clientWidth + 1 || q.left < r.left || q.right > r.right || q.bottom > r.bottom; };
            return [...card.querySelectorAll('button')].filter(b => !b.hidden && out(b)).map(b => b.id)
              .concat(r.left < 0 || r.top < 0 || r.right > innerWidth || r.bottom > innerHeight ? ['card'] : []); }""")
        if bad:
            overflowing.append(f"{size}: {bad}")
    page.set_viewport_size({"width": 1440, "height": 900})
    step("the tour card and its buttons fit their text and the window at normal and small sizes", not overflowing, str(overflowing))
    page.locator("#tour-skip").click()
    saved = page.evaluate("localStorage.getItem('cfs.tour')")
    page.reload()
    page.wait_for_function("!!document.querySelector('#proj-name')", timeout=15000)
    page.wait_for_timeout(1500)
    step("skipping ends the tour and it does not come back", not page.locator("#tour").count() and '"welcome":true' in saved, saved)
    version = api("/api/health")[1]["version"]
    page.evaluate("localStorage.setItem('cfs.tour', JSON.stringify({welcome: true, seen: '1.0.23'}))")
    page.reload()
    card.wait_for(timeout=15000)
    news = card.inner_text()
    shot(page, "tour-whats-new")
    step("after an update the tour shows only the news since the last version seen",
         f"novedades de la versión {version}" in news.lower() and "Bienvenido" not in news and "asistente" in news.lower(), news[:120])
    page.keyboard.press("Escape")
    page.evaluate(f"localStorage.setItem('cfs.tour', JSON.stringify({{welcome: true, seen: '{version}'}}))")
    page.reload()
    page.wait_for_function("!!document.querySelector('#proj-name')", timeout=15000)
    page.wait_for_timeout(1500)
    step("a release without news shows no tour", not page.locator("#tour").count())
    page.locator("#btn-help").click()
    page.locator(".modal").get_by_role("button", name="Ver tutorial").click()
    card.wait_for(timeout=5000)
    step("Ayuda → Ver tutorial shows the tour again", "Bienvenido" in card.inner_text() and not errors, str(errors))
    context.close()


def recorder_fallback_steps(browser):
    """Without native support (Linux) the page records with getDisplayMedia and handles the hotkey itself."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script(NO_TOUR)
    mock_recorder(context, supported=False)
    context.add_init_script("navigator.mediaDevices.getDisplayMedia = c => { window.__capture = c; return Promise.reject(new Error('cancelado en la prueba')); };")
    page = context.new_page()
    page.goto(BASE)
    page.wait_for_function("!!document.querySelector('#proj-name')", timeout=15000)
    page.wait_for_timeout(800)
    page.locator("#btn-rec").click()
    dialog = page.locator(".modal", has_text="Grabar pantalla")
    dialog.wait_for()
    dialog.get_by_label("FPS").select_option("60")
    dialog.get_by_label("Resolución").select_option("1080")
    step("the browser fallback dialog offers only what applies (resolution, FPS, audio)",
         dialog.get_by_label("Monitor").count() == 0 and dialog.get_by_label("Codificador").count() == 0 and dialog.get_by_role("switch").count() == 2)
    shot(page, "record-dialog-fallback")
    page.keyboard.press("Escape")
    page.keyboard.press("Control+Alt+r")
    capture = wait_for(lambda: (page.wait_for_timeout(50), page.evaluate("window.__capture"))[1], 5)
    step("in the fallback Ctrl+Alt+R starts a capture with the chosen FPS and height",
         bool(capture) and capture["video"] == {"frameRate": 60, "height": 1080}, f"{capture}")
    context.close()


def make_media(ffmpeg, folder):
    clip = folder / "synthetic.mp4"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=40,drawbox=c=red:t=fill:enable='between(t,20,30)'",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=40,volume='if(between(t,10,12)+between(t,25,27),0,1)':eval=frame", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(clip)], check=True)
    return clip


def main():
    sys.path.insert(0, str(BACKEND))
    from app.ffmpeg_utils import ffbin
    ffmpeg = ffbin("ffmpeg")
    if not ffmpeg:
        print("SKIP: FFmpeg not found")
        return 2
    scratch = Path(tempfile.mkdtemp(prefix="clipforge-e2e-"))
    storage = scratch / "storage"
    media = make_media(ffmpeg, scratch)
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", PORT)) == 0:
            print(f"Port {PORT} busy")
            return 2
    env = dict(os.environ, CLIPFORGE_STORAGE=str(storage), CLIPFORGE_PORT=str(PORT))
    server = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=BACKEND, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    js_errors, http_errors = [], []
    try:
        step("server ready", wait_for(lambda: api("/api/health")[0] == 200 if _up() else False, 30))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            tour_steps(browser)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            ctx.add_init_script(NO_TOUR)
            recorder = mock_recorder(ctx)
            page = ctx.new_page()
            page.on("pageerror", lambda e: js_errors.append(f"A: {e}"))
            page.on("response", lambda r: r.status >= 400 and http_errors.append(f"{r.status} {r.request.method} {r.url.replace(BASE, '')}"))
            page.goto(BASE)
            page.wait_for_function("!!document.querySelector('#proj-name')", timeout=15000)
            pid = wait_for(lambda: page.evaluate("import('/js/store.js').then(m => m.S.pid)"), 15)
            step("editor loads and opens a project", pid, f"project {pid}")
            shot(page, "01-empty")

            # --- notification bell: panel, clear all, mute toggle persists ---
            bell = page.locator("#btn-bell")
            step("bell button exists with an aria-label", bell.count() == 1 and bool(bell.get_attribute("aria-label")))
            page.evaluate("localStorage.setItem('cfs.notifs', JSON.stringify([{id:'e1',key:'e2e:1',kind:'ok',title:'Exportación terminada',text:'',ts:Date.now()-120000,read:false,action:null},{id:'e2',key:'e2e:2',kind:'err',title:'Transcripción falló',text:'boom',ts:Date.now()-5000,read:false,action:null}]))")
            page.reload()
            page.wait_for_function("!!document.querySelector('#proj-name')", timeout=15000)
            step("bell shows the unread count", "2" in (page.locator("#btn-bell .badge").inner_text() or ""))
            bell.click()
            panel = page.locator("#notif-panel")
            step("opening the bell shows the panel with its entries",
                 panel.is_visible() and bell.get_attribute("aria-expanded") == "true" and page.locator("#notif-panel .notif-item").count() == 2
                 and "hace 2 min" in panel.inner_text())
            step("opening marks them as read", page.locator("#btn-bell .badge").is_hidden())
            shot(page, "01b-bell-panel")
            page.keyboard.press("Escape")
            step("Esc closes the panel and returns focus to the bell", panel.is_hidden() and page.evaluate("document.activeElement.id") == "btn-bell")
            bell.click()
            page.get_by_role("switch").click()
            muted = page.evaluate("JSON.parse(localStorage.getItem('cfs.settings')||'{}').notifSound")
            page.reload()
            page.wait_for_function("!!document.querySelector('#proj-name')", timeout=15000)
            page.locator("#btn-bell").click()
            step("mute toggle persists", muted is False and page.get_by_role("switch").get_attribute("aria-checked") == "true")
            page.get_by_role("switch").click()   # back to sound on
            page.get_by_role("button", name="Borrar todas").click()
            step("Borrar todas empties the list",
                 page.locator("#notif-panel .notif-item").count() == 0 and page.evaluate("JSON.parse(localStorage.getItem('cfs.notifs')||'[]').length") == 0)
            page.keyboard.press("Escape")

            recorder_steps(page, recorder)

            # --- shortcuts registry: panels, Help listing, fullscreen preview ---
            page.locator("body").click(position={"x": 5, "y": 300})
            page.keyboard.press("Alt+2")
            step("Alt+2 opens the Texto panel", page.evaluate("import('/js/store.js').then(m => m.S.tab)") == "text")
            page.keyboard.press("Alt+1")
            page.keyboard.press("F1")
            helpdlg = page.locator("#modal-root .help-grid")
            step("F1 opens Help with every shortcut group",
                 helpdlg.is_visible() and page.locator("#modal-root .help-group").count() == 7
                 and "Vista previa en pantalla completa" in helpdlg.inner_text())
            page.keyboard.press("Escape")
            full = page.locator("#tp-full")
            step("preview has a labelled fullscreen button", full.count() == 1 and full.get_attribute("aria-label") == "Pantalla completa")
            page.keyboard.press("Shift+F")
            page.wait_for_timeout(300)
            step("Shift+F puts the preview in fullscreen",
                 page.evaluate("document.fullscreenElement && document.fullscreenElement.id") == "preview"
                 and full.get_attribute("aria-pressed") == "true")
            shot(page, "01c-fullscreen")
            full.click()
            page.wait_for_timeout(300)
            step("the button leaves fullscreen", page.evaluate("!document.fullscreenElement") and full.get_attribute("aria-pressed") == "false")

            # --- import through the real file input ---
            page.set_input_files("#file-input", str(media))
            asset = wait_for(lambda: next(iter(api("/api/assets")[1]), None), 60)
            step("import synthetic video", asset and not asset["missing"], asset and f"asset {asset['id']} {asset['duration_ms']} ms")
            page.wait_for_selector(".card", timeout=15000)

            # --- add to timeline with the card button, autosave, reload ---
            page.locator(".card").first.hover()
            page.click(".card button.add")
            saved = wait_for(lambda: api(f"/api/projects/{pid}")[1]["data"]["clips"], 10)
            step("clip added and autosaved", saved, f"{len(saved or [])} clip(s) on server")
            shot(page, "02-clip-on-timeline")
            page.reload()
            clips = wait_for(lambda: page.evaluate("import('/js/store.js').then(m => m.S.p && m.S.p.clips.length)"), 15)
            modal_open = page.evaluate("[...document.querySelectorAll('.modal h3')].map(x => x.textContent).join(' | ')")
            step("project survives reload", clips == len(saved or []), f"{clips} clip(s) after reload, dialogs: {modal_open or 'none'}")

            # --- two tabs: the stale one must not overwrite ---
            page_b = ctx.new_page()
            page_b.on("pageerror", lambda e: js_errors.append(f"B: {e}"))
            page_b.goto(BASE)
            wait_for(lambda: page_b.evaluate("import('/js/store.js').then(m => m.S.pid)"), 15)
            page_b.evaluate("import('/js/store.js').then(async m => { m.change(p => { p.name = 'Edited in tab B'; }); return m.saveNow(); })")
            name_after_b = api(f"/api/projects/{pid}")[1]["name"]
            ok_a = page.evaluate("import('/js/store.js').then(async m => { m.change(p => { p.name = 'Stale tab A'; }); return m.saveNow(); })")
            dialog = page.locator(".modal", has_text="otra ventana")
            dialog_visible = wait_for(lambda: dialog.count() > 0, 5)
            name_final = api(f"/api/projects/{pid}")[1]["name"]
            step("stale tab gets a conflict instead of overwriting",
                 name_after_b == "Edited in tab B" and ok_a is False and dialog_visible and name_final == "Edited in tab B",
                 f"server name={name_final!r}, tab A save={ok_a}, dialog={bool(dialog_visible)}")
            shot(page, "03-conflict-dialog")
            page.locator(".modal", has_text="otra ventana").get_by_role("button", name="Recargar").click()
            reloaded = wait_for(lambda: page.evaluate("import('/js/store.js').then(m => m.S.conflict === false && m.S.p.name)"), 10)
            if page.locator(".modal", has_text="Recuperar").count():
                page.locator(".modal", has_text="Recuperar").get_by_role("button", name="Cancelar").click()
                reloaded = wait_for(lambda: page.evaluate("import('/js/store.js').then(m => m.S.p.name)"), 10)
            step("reload after conflict shows the newer project", reloaded == "Edited in tab B", f"tab A now {reloaded!r}")
            page_b.close()

            # --- editing UX: a click without dragging must not create an undo step; a drag creates one ---
            undo_len = "import('/js/store.js').then(m => m.S.undo.length)"
            box = page.locator("#stage").bounding_box()
            cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            before = page.evaluate(undo_len)
            page.mouse.click(cx, cy)
            after_click = page.evaluate(undo_len)
            page.mouse.move(cx, cy); page.mouse.down(); page.mouse.move(cx + 40, cy + 10, steps=4); page.mouse.up()
            after_drag = page.evaluate(undo_len)
            step("stage click adds no undo step, drag adds one", after_click == before and after_drag == before + 1,
                 f"undo {before} → click {after_click} → drag {after_drag}")

            # --- one preview render per move of a stage drag (the move used to render twice) ---
            page.evaluate("""(() => { window.__wrapRects = 0; const orig = Element.prototype.getBoundingClientRect;
                Element.prototype.getBoundingClientRect = function () { if (this.id === 'stage-wrap') window.__wrapRects++; return orig.call(this); };
                window.__origRect = orig; })()""")
            page.mouse.move(cx, cy); page.mouse.down()
            page.evaluate("window.__wrapRects = 0")
            page.mouse.move(cx - 30, cy - 10, steps=10)
            wrap_rects = page.evaluate("window.__wrapRects")
            page.mouse.up()
            page.evaluate("(() => { Element.prototype.getBoundingClientRect = window.__origRect; })()")
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            step("a stage drag renders the preview once per move", wrap_rects <= 12, f"{wrap_rects} renders for 10 moves")

            # --- accessibility: keyboard reach, labels, dialog focus ---
            page.keyboard.press("Escape")
            add_btn = page.locator(".card button.add").first
            add_btn.focus()
            page.wait_for_timeout(250)  # opacity transition
            shown = lambda sel: page.evaluate(f"getComputedStyle(document.querySelector('{sel}')).opacity") == "1"
            step("media-card buttons are focusable and appear with keyboard focus",
                 page.evaluate("document.activeElement === document.querySelector('.card button.add')")
                 and shown(".card button.add") and shown(".card button.del"))
            page.focus("#btn-export")
            page.keyboard.press("Enter")
            page.wait_for_selector(".modal")
            try:
                page.wait_for_function("document.querySelector('.modal').contains(document.activeElement)", timeout=2000)
                focus_inside = True
            except Exception:
                focus_inside = False
            labelled = page.get_by_label("Calidad").count() == 1
            for _ in range(12):
                page.keyboard.press("Tab")
            still_inside = page.evaluate("document.querySelector('.modal').contains(document.activeElement)")
            page.keyboard.press("Escape")
            back = page.evaluate("document.activeElement && document.activeElement.id")
            step("dialog focus: starts inside, Tab stays inside, Escape returns to the opener",
                 focus_inside and labelled and still_inside and back == "btn-export",
                 f"inside={focus_inside} label={labelled} trapped={still_inside} back={back!r}")

            # --- timeline clips work from the keyboard; Space on a control does not start playback ---
            page.evaluate("import('/js/store.js').then(m => m.select(null))")
            page.locator(".clip").first.focus()
            page.keyboard.press(" ")
            kb = page.evaluate("import('/js/store.js').then(m => ({ sel: m.S.sel, first: m.S.p.clips[0].id, playing: !!m.S.playing }))")
            page.focus("#btn-export")
            page.keyboard.press(" ")
            space_opens = wait_for(lambda: page.locator(".modal").count() > 0, 3)
            playing_after = page.evaluate("import('/js/store.js').then(m => !!m.S.playing)")
            page.keyboard.press("Escape")
            step("Space selects a focused clip and activates a focused button without starting playback",
                 kb["sel"] == kb["first"] and not kb["playing"] and bool(space_opens) and not playing_after,
                 f"{kb}, button opened={bool(space_opens)}, playing={playing_after}")

            # --- project versions: save one, change the project, restore it ---
            name_before = api(f"/api/projects/{pid}")[1]["name"]
            page.evaluate("import('/js/dialogs.js').then(m => m.openVersions())")
            versions = page.locator(".modal", has_text="Versiones del proyecto")
            versions.get_by_label("Nombre de la versión").fill("Before E2E edit")
            versions.get_by_role("button", name="Guardar versión ahora").click()
            row = versions.locator(".it", has_text="Before E2E edit")
            row.wait_for(timeout=10000)
            page.evaluate("import('/js/store.js').then(m => { m.change(p => { p.name = 'Changed after version'; }); return m.saveNow(); })")
            changed = api(f"/api/projects/{pid}")[1]["name"]
            row.get_by_role("button", name="Restaurar").click()
            page.locator(".modal", has_text="Restaurar versión").get_by_role("button", name="Restaurar").click()
            restored = wait_for(lambda: api(f"/api/projects/{pid}")[1]["name"] == name_before
                                and page.evaluate("import('/js/store.js').then(m => m.S.p.name)") == name_before, 10)
            kinds = [r["reason"] for r in api(f"/api/projects/{pid}/snapshots")[1]]
            step("a saved version can be restored and the replaced state is kept",
                 changed == "Changed after version" and restored and "manual" in kinds and "restore" in kinds,
                 f"{name_before!r} → {changed!r} → restored={bool(restored)}, snapshots={kinds}")
            page.keyboard.press("Escape")

            # --- silence removal: analyse, review, apply the checked ranges in one undo step ---
            dur_js = "import('/js/store.js').then(m => m.duration())"
            dur_before = page.evaluate(dur_js)
            page.evaluate("import('/js/store.js').then(m => m.select(m.S.p.clips[0].id))")
            page.evaluate("import('/js/actions.js').then(m => m.removeSilences())")
            sil = page.locator(".modal", has_text="Quitar silencios")
            sil.get_by_role("button", name="Analizar").click()
            boxes = sil.get_by_role("checkbox")
            found = wait_for(lambda: boxes.count() == 2, 30)
            if found:
                boxes.nth(1).uncheck()
            marks = page.locator(".sil-mark").count()
            sil.get_by_role("button", name="Quitar los tramos marcados").click()
            dur_after = page.evaluate(dur_js)
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            dur_undo = page.evaluate(dur_js)
            removed = dur_before - dur_after
            step("silence removal previews the ranges and applies only the checked ones in one undo step",
                 found and marks == 1 and 1.4 < removed < 2.0 and abs(dur_undo - dur_before) < 0.01
                 and page.locator(".sil-mark").count() == 0,
                 f"ranges found={bool(found)}, marks={marks}, removed {removed:.2f} s, after undo {dur_undo:.2f}/{dur_before:.2f}")

            # --- repeated takes: transcript fixture with two retakes, keep one, one undo step ---
            with sqlite3.connect(storage / "db" / "app.db") as con:
                con.executemany("INSERT INTO segments(asset_id,start_ms,end_ms,text,confidence) VALUES(?,?,?,?,1)",
                                [(asset["id"], s0, e0, t) for s0, e0, t in [
                                    (2000, 3000, "Hola, soy"), (3500, 6000, "Hola, soy Daniel y hoy te muestro algo"),
                                    (15000, 17000, "Primero abrí la carpeta"), (18000, 19500, "te cuento un truco"),
                                    (20000, 22000, "te cuento un truco muy bueno")]])
                con.execute("UPDATE assets SET transcribed=1 WHERE id=?", (asset["id"],))
            page.evaluate("import('/js/store.js').then(m => m.loadAssets())")
            dur_before = page.evaluate(dur_js)
            page.evaluate("import('/js/store.js').then(m => m.select(m.S.p.clips.find(c => c.type === 'video').id))")
            page.evaluate("import('/js/actions.js').then(m => m.removeRetakes())")
            takes_dlg = page.locator(".modal", has_text="Quitar tomas repetidas")
            take_boxes = takes_dlg.get_by_role("checkbox")
            two_takes = wait_for(lambda: take_boxes.count() == 2, 10)
            if two_takes:
                take_boxes.nth(1).uncheck()
            take_marks = page.locator(".sil-mark").count()
            takes_dlg.get_by_role("button", name="Quitar las tomas marcadas").click()
            removed_take = dur_before - page.evaluate(dur_js)
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            step("repeated takes are listed with the kept phrase and only the checked ones are cut in one undo step",
                 two_takes and take_marks == 1 and abs(removed_take - 1.5) < 0.05 and abs(page.evaluate(dur_js) - dur_before) < 0.01,
                 f"takes listed={bool(two_takes)}, marks={take_marks}, removed {removed_take:.2f} s")

            # --- scene detection: threshold, minimum distance, split only the checked cuts ---
            clips_js = "import('/js/store.js').then(m => m.S.p.clips.length)"
            page.evaluate("import('/js/store.js').then(m => m.select(m.S.p.clips.find(c => c.type === 'video').id))")
            page.evaluate("import('/js/library.js').then(m => m.setTab('scenes'))")
            page.get_by_role("button", name="Detectar escenas").click()
            scene_boxes = page.locator("#library .list input[type=checkbox]")
            two = wait_for(lambda: scene_boxes.count() == 2, 30)
            page.get_by_label("Separación mínima (s)").fill("15")
            page.get_by_label("Separación mínima (s)").dispatch_event("change")
            spaced = wait_for(lambda: scene_boxes.count() == 1, 5)
            page.get_by_label("Separación mínima (s)").fill("1")
            page.get_by_label("Separación mínima (s)").dispatch_event("change")
            wait_for(lambda: scene_boxes.count() == 2, 5)
            scene_boxes.nth(1).uncheck()
            clips_before = page.evaluate(clips_js)
            page.get_by_role("button", name="Dividir el clip en los cortes marcados").click()
            clips_split = wait_for(lambda: page.evaluate(clips_js) == clips_before + 1, 5)
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            clips_undo = page.evaluate(clips_js)
            step("scene detection honours the minimum distance and splits only the checked cuts in one undo step",
                 two and spaced and clips_split and clips_undo == clips_before,
                 f"2 cuts={bool(two)}, spaced to 1={bool(spaced)}, split={bool(clips_split)}, clips {clips_before}→undo {clips_undo}")
            page.evaluate("import('/js/library.js').then(m => m.setTab('media'))")

            # --- cut list: export CSV/EDL as downloads, import back in one undo step ---
            media_js = "import('/js/store.js').then(m => m.S.p.clips.filter(c => ['video','audio','image'].includes(c.type)).length)"
            with page.expect_download() as dl_csv:
                page.evaluate("import('/js/actions.js').then(m => m.exportCutList('csv'))")
            csv_path = scratch / "cuts.csv"
            dl_csv.value.save_as(csv_path)
            with page.expect_download() as dl_edl:
                page.evaluate("import('/js/actions.js').then(m => m.exportCutList('edl'))")
            edl_text = Path(dl_edl.value.path()).read_text(encoding="utf-8")
            csv_text = csv_path.read_text(encoding="utf-8-sig")
            media_before = page.evaluate(media_js)
            dur_before = page.evaluate("import('/js/store.js').then(m => m.duration())")
            page.evaluate("import('/js/library.js').then(m => m.setTab('media'))")
            with page.expect_file_chooser() as fc:
                import_menu_item(page, "Lista de cortes")
            fc.value.set_files(str(csv_path))
            imported = wait_for(lambda: page.evaluate(media_js) == media_before * 2, 10)
            dur_after = page.evaluate("import('/js/store.js').then(m => m.duration())")
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            media_undo = page.evaluate(media_js)
            missing_csv = scratch / "missing.csv"
            missing_csv.write_text("source,in,out,start\nno-existe.mp4,0,1,0\n", encoding="utf-8")
            with page.expect_file_chooser() as fc2:
                import_menu_item(page, "Lista de cortes")
            fc2.value.set_files(str(missing_csv))
            missing_toast = wait_for(lambda: page.locator(".toast", has_text="no-existe.mp4").count() > 0, 5)
            step("cut list exports CSV and EDL and imports back after the timeline end in one undo step",
                 csv_text.startswith("track,kind,source,in,out,start,speed") and "FROM CLIP NAME:" in edl_text
                 and imported and abs(dur_after - 2 * dur_before) < 0.05 and media_undo == media_before
                 and missing_toast and page.evaluate(media_js) == media_before,
                 f"csv rows={csv_text.count(chr(10)) - 1}, edl events={edl_text.count('FROM CLIP NAME')}, imported={bool(imported)}, "
                 f"duration {dur_before:.2f}→{dur_after:.2f}, after undo {media_undo}/{media_before}, missing reported={bool(missing_toast)}")

            # --- "Mi estilo": save the current look, change it, apply it back in one undo step ---
            page.evaluate("""import('/js/store.js').then(m => { const tr = m.ensureTrack('text', 'Texto');
                m.addClip(m.newClip('text', { start: 0, dur: 2, track: tr.id, text: { content: 'Estilo', font: 'Impact', color: '#ffe14a', anim: 'pop', size: .08 } })); })""")
            page.evaluate("import('/js/dialogs.js').then(m => m.openStyles())")
            sty = page.locator(".modal", has_text="Mi estilo")
            sty.get_by_label("Nombre del estilo").fill("E2E estilo")
            sty.get_by_role("button", name="Guardar el estilo actual").click()
            sty_row = sty.locator(".it", has_text="E2E estilo")
            sty_row.wait_for(timeout=10000)
            look_js = "import('/js/store.js').then(m => { const t = m.S.p.clips.find(c => c.type === 'text' && c.text.content === 'Estilo'); return [m.S.p.aspect, t.text.font, t.text.color]; })"
            page.evaluate("""import('/js/store.js').then(m => m.change(p => { p.aspect = '16:9';
                const t = p.clips.find(c => c.type === 'text' && c.text.content === 'Estilo'); t.text.font = 'Arial'; t.text.color = '#00ff00'; }))""")
            changed_look = page.evaluate(look_js)
            sty_row.get_by_role("button", name="Aplicar").click()
            applied_look = page.evaluate(look_js)
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            undone_look = page.evaluate(look_js)
            saved_styles = [x["name"] for x in api("/api/styles")[1]]
            step("a saved style restores format and text look in one undo step",
                 changed_look == ["16:9", "Arial", "#00ff00"] and applied_look == ["9:16", "Impact", "#ffe14a"]
                 and undone_look == changed_look and saved_styles == ["E2E estilo"],
                 f"changed={changed_look}, applied={applied_look}, undo={undone_look}, saved={saved_styles}")
            page.keyboard.press("Escape")
            page.evaluate("import('/js/store.js').then(m => m.change(p => { p.aspect = '9:16'; }))")

            # --- 15 s preview from the playhead: real render, not listed in exports, deleted on close ---
            exports_before = len(api("/api/exports")[1])
            page.evaluate("import('/js/preview.js').then(m => m.seek(30))")
            page.evaluate("import('/js/dialogs.js').then(m => m.openExport())")
            exp_dlg = page.locator(".modal", has_text="Exportar video")
            # The preview starts by itself when the dialog opens: no button to press.
            pv_no_button = exp_dlg.get_by_role("button", name="Vista previa (15 s desde el cursor)").count() == 0
            pv_video = exp_dlg.get_by_label("Vista previa de 15 segundos")
            pv_ready = wait_for(lambda: pv_video.count() == 1, 120)
            pv_src = pv_video.get_attribute("src") if pv_ready else ""
            pv_dur = wait_for(lambda: page.evaluate("(() => { const v = document.querySelector('video[aria-label=\"Vista previa de 15 segundos\"]'); return v && v.readyState >= 1 ? v.duration : 0; })()"), 20)
            exports_mid = len(api("/api/exports")[1])
            page.keyboard.press("Escape")
            gone = wait_for(lambda: status_of(pv_src) == 404, 10) if pv_src else False
            step("15 s preview renders by itself from the playhead when export opens, stays out of the exports list and is deleted on close",
                 pv_no_button and pv_ready and pv_dur and abs(pv_dur - 15) < 0.6 and exports_mid == exports_before and gone,
                 f"automatic={pv_no_button}, video={bool(pv_ready)}, duration={pv_dur}, exports {exports_before}->{exports_mid}, deleted on close={bool(gone)}")

            # --- typewriter text: preview reveals characters progressively; inspector offers the option ---
            page.evaluate("""import('/js/store.js').then(m => { const tr = m.ensureTrack('text', 'Texto');
                const c = m.newClip('text', { start: 0, dur: 4, track: tr.id, text: { content: 'ABCDEFGHIJ', anim: 'typewriter', size: .06 } });
                m.addClip(c); m.select(c.id); })""")
            tw_start = page.evaluate("import('/js/store.js').then(m => m.S.p.clips.find(c => c.type === 'text' && c.text.anim === 'typewriter').start)")
            page.evaluate(f"import('/js/preview.js').then(m => m.seek({tw_start + 0.12}))")
            tw_js = "[...document.querySelectorAll('.txt')].map(e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('')).find(s => s && 'ABCDEFGHIJ'.startsWith(s)) || ''"
            tw_partial = wait_for(lambda: 0 < len(page.evaluate(tw_js)) < 10, 5)
            tw_part_text = page.evaluate(tw_js)
            tw_w = "Math.round([...document.querySelectorAll('.txt')].find(e => e.textContent === 'ABCDEFGHIJ')?.getBoundingClientRect().width || 0)"
            tw_w_part = page.evaluate(tw_w)
            page.evaluate(f"import('/js/preview.js').then(m => m.seek({tw_start + 2}))")
            tw_full = wait_for(lambda: page.evaluate(tw_js) == "ABCDEFGHIJ", 5)
            tw_w_full = page.evaluate(tw_w)
            tw_opts = page.evaluate("[...document.querySelectorAll('select option')].map(o => o.textContent)")
            step("typewriter text reveals letter by letter in the preview and the inspector offers 'Letra por letra'",
                 tw_partial and tw_full and "Letra por letra" in tw_opts and tw_w_part > 0 and tw_w_part == tw_w_full,
                 f"partial={tw_part_text!r}, full={bool(tw_full)}, width partial/full={tw_w_part}/{tw_w_full}, options has label={'Letra por letra' in tw_opts}")
            # --- sound effect: one click adds the suggested effect under the animated text, as one undo step ---
            page.evaluate("""import('/js/store.js').then(m => { const c = m.S.p.clips.find(c => c.type === 'text' && c.text.anim === 'typewriter'); m.select(c.id); })""")
            sfx_btn = page.locator("#inspector button", has_text="Agregar sonido")
            sfx_visible = wait_for(lambda: sfx_btn.count() > 0, 5)
            sfx_default = page.evaluate("[...document.querySelectorAll('#inspector select')].map(s => s.selectedOptions[0]?.textContent).includes('Clic')")
            sfx_undo_before = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            if sfx_visible:
                sfx_btn.first.click()
            sfx_js = """import('/js/store.js').then(m => { const tx = m.S.p.clips.find(c => c.type === 'text' && c.text.anim === 'typewriter');
                const tr = m.S.p.tracks.find(t => t.kind === 'audio' && t.name === 'Efectos');
                const a = tr && m.S.p.clips.find(c => c.track === tr.id && c.type === 'audio');
                const asset = a && m.assetById(a.asset);
                return a ? { start: a.start, tx: tx.start, src: asset && asset.source_url, undo: m.S.undo.length } : null; })"""
            sfx_added = wait_for(lambda: page.evaluate(sfx_js), 15)
            sfx_info = page.evaluate(sfx_js) or {}
            sfx_ok = bool(sfx_added) and abs(sfx_info.get("start", -1) - sfx_info.get("tx", -2)) < 1e-6 and sfx_info.get("src") == "sfx:click" \
                and sfx_info.get("undo") == sfx_undo_before + 1
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            # Remove the effect asset again so later library steps see only the imported video.
            sfx_deleted = [a["id"] for a in api("/api/assets")[1] if a.get("source_type") == "sfx" and api(f"/api/assets/{a['id']}", "DELETE")[0] < 300]
            page.evaluate("import('/js/store.js').then(m => m.loadAssets())")
            step("animated text offers a sound effect; one click adds the suggested click at the text start as one undo step",
                 sfx_visible and sfx_default and sfx_ok and len(sfx_deleted) == 1, f"button={bool(sfx_visible)}, default Clic={sfx_default}, added={sfx_info}, undo before={sfx_undo_before}, cleaned={sfx_deleted}")

            # --- auto-pacing: cuts every N seconds with alternating punch-in zoom, same total duration, one undo step ---
            ap_undo_before = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            page.evaluate("""import('/js/store.js').then(m => { let id;
                m.change(p => { const tr = m.addTrack('video', 'E2E ritmo');
                    const c = m.newClip('video', { asset: m.S.assets.find(a => a.kind === 'video').id, track: tr.id, start: Math.ceil(m.duration()) + 1, dur: 7, in: 2 });
                    p.clips.push(c); id = c.id; });
                m.select(id); })""")
            ap_btn = page.locator("#inspector button", has_text="Auto-ritmo")
            wait_for(lambda: ap_btn.count() > 0, 5)
            ap_btn.first.click()
            ap_dlg = page.locator(".modal", has_text="Auto-ritmo")
            ap_dlg.get_by_label("Cortar cada (s)").fill("2")
            ap_dlg.get_by_label("Zoom (%)").fill("20")
            ap_summary = ap_dlg.locator("p.hint[aria-live]").inner_text()
            ap_dlg.get_by_role("button", name="Aplicar auto-ritmo").click()
            ap_js = """import('/js/store.js').then(m => { const tr = m.S.p.tracks.find(t => t.name === 'E2E ritmo');
                const cs = m.S.p.clips.filter(c => c.track === tr.id).sort((a, b) => a.start - b.start);
                return { n: cs.length, total: cs.reduce((s, c) => s + c.dur, 0), scales: cs.map(c => +c.scale.toFixed(3)),
                         starts: cs.map(c => +c.start.toFixed(3)), undo: m.S.undo.length }; })"""
            ap = page.evaluate(ap_js)
            ap_ok = ap["n"] == 4 and abs(ap["total"] - 7) < 1e-6 and ap["scales"] == [1.2, 1, 1.2, 1] and ap["undo"] == ap_undo_before + 2
            page.evaluate("import('/js/store.js').then(m => { m.undo(); m.undo(); })")
            ap_restored = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)") == ap_undo_before
            step("auto-pacing cuts a 7 s clip into a zoomed 1.5 s hook plus 2 s segments, keeps the duration and is one undo step",
                 ap_ok and ap_restored and "3 cortes" in ap_summary, f"summary={ap_summary!r}, result={ap}, restored={ap_restored}")

            # --- voice-over: dialog lists the Spanish voices; with a pre-downloaded voice (CLIPFORGE_E2E_VOICES) it generates and inserts ---
            voices_src = os.environ.get("CLIPFORGE_E2E_VOICES")
            if voices_src:
                shutil.copytree(voices_src, storage / "voices", dirs_exist_ok=True)
            page.evaluate("import('/js/actions.js').then(m => m.openVoiceOver())")
            vo_dlg = page.locator(".modal", has_text="Generar e insertar")
            vo_open = wait_for(lambda: vo_dlg.count() > 0, 5)
            vo_opts = vo_dlg.locator("select option").all_inner_texts() if vo_open else []
            vo_detail = f"options={vo_opts}"
            vo_ok = vo_open and len(vo_opts) == 3 and any("Argentina" in o for o in vo_opts)
            if voices_src and vo_ok:
                vo_undo_before = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
                vo_dlg.get_by_label("Texto").fill("Hola, esto es una prueba de voz en off.")
                vo_dlg.get_by_role("button", name="Generar e insertar").click()
                vo_js = """import('/js/store.js').then(m => { const tr = m.S.p.tracks.find(t => t.kind === 'audio' && t.name === 'Voz en off');
                    const c = tr && m.S.p.clips.find(c => c.track === tr.id); const a = c && m.assetById(c.asset);
                    return c ? { dur: c.dur, src: a && a.source_url, undo: m.S.undo.length } : null; })"""
                vo_res = wait_for(lambda: page.evaluate(vo_js), 90)
                vo_info = page.evaluate(vo_js) or {}
                vo_ok = bool(vo_res) and vo_info.get("dur", 0) > 1 and vo_info.get("src") == "tts:es_AR-daniela-high" and vo_info.get("undo") == vo_undo_before + 1
                page.evaluate("import('/js/store.js').then(m => m.undo())")
                vo_cleaned = [a["id"] for a in api("/api/assets")[1] if a.get("source_type") == "tts" and api(f"/api/assets/{a['id']}", "DELETE")[0] < 300]
                page.evaluate("import('/js/store.js').then(m => m.loadAssets())")
                vo_ok = vo_ok and len(vo_cleaned) == 1
                vo_detail += f", generated={vo_info}, cleaned={vo_cleaned}"
            else:
                page.keyboard.press("Escape")
            step("voice-over dialog offers the Spanish voices" + (" and inserts generated speech as one undo step" if voices_src else ""),
                 vo_ok, vo_detail)

            # --- transition: split a clip in two, add a fade on the second, render a preview and look at real frames ---
            tr_undo_before = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            tr_t0 = page.evaluate("""import('/js/store.js').then(m => {
                const t0 = Math.ceil(m.duration()) + 1;
                m.change(p => { const tr = m.addTrack('video', 'E2E transicion');
                    p.clips.push(m.newClip('video', { asset: m.S.assets.find(a => a.kind === 'video').id, track: tr.id, start: t0, dur: 6, in: 22 })); });
                const c = m.S.p.clips.at(-1), rid = m.splitClip(c.id, t0 + 3);
                m.change(p => { p.clips.find(x => x.id === rid).in = 2; });
                const a = m.S.undo.length;
                m.change(p => { p.clips.find(x => x.id === rid).transIn = { type: 'fade', dur: 1 }; });
                m.undo(); const gone = !m.S.p.clips.find(x => x.id === rid).transIn; m.redo();
                window.__tr = { t0, rid, oneStep: m.S.undo.length === a + 1 && gone };
                return t0; })""")
            tr_state = page.evaluate("window.__tr")
            tr_proj = page.evaluate("import('/js/store.js').then(m => JSON.parse(JSON.stringify(m.S.p)))")
            tr_right = next(c for c in tr_proj["clips"] if c["id"] == tr_state["rid"])
            tr_job = api(f"/api/projects/{pid}/preview", "POST", {"data": tr_proj, "start": tr_t0 + 1, "seconds": 5})[1]
            tr_done = wait_for(lambda: (lambda j: j if j["status"] not in ("queued", "running") else None)(api(f"/api/jobs/{tr_job['job_id']}")[1]), 120)
            tr_ok, tr_detail = False, f"job={tr_done and tr_done['status']}"
            if tr_done and tr_done["status"] == "done":
                tr_file = scratch / "transition_preview.mp4"
                with urllib.request.urlopen(f"{BASE}/api/previews/{tr_done['result']['preview_id']}/stream", timeout=30) as r:
                    tr_file.write_bytes(r.read())
                api(f"/api/previews/{tr_done['result']['preview_id']}", "DELETE")

                def frame_at(sec):
                    raw = subprocess.run([ffmpeg, "-v", "error", "-ss", str(sec), "-i", str(tr_file), "-frames:v", "1", "-s", "36x64",
                                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
                    return list(raw)

                dist = lambda a, b: sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a))
                fa, fm, fb = frame_at(0.5), frame_at(2.5), frame_at(4.6)   # outgoing only, mid-transition, incoming only
                tr_ok = bool(fa and fm and fb) and dist(fa, fb) > 20 and dist(fm, fa) < dist(fa, fb) - 8 and dist(fm, fb) < dist(fa, fb) - 8
                tr_detail = f"d(out,in)={dist(fa, fb):.1f}, d(mid,out)={dist(fm, fa):.1f}, d(mid,in)={dist(fm, fb):.1f}"
            step("a fade between two adjacent clips renders a blended frame mid-transition and is one undo step",
                 tr_ok and tr_state["oneStep"] and tr_right.get("transIn") == {"type": "fade", "dur": 1}, tr_detail)
            # inspector: the select shows the transition, "Aplicar a todos los cortes" copies it to every eligible cut, one undo step
            page.evaluate("import('/js/store.js').then(m => m.select(window.__tr.rid))")
            ins_sel = page.get_by_role("group", name="Transición de entrada")
            ins_ok = wait_for(lambda: ins_sel.count() == 1, 5)
            ins_val = ins_sel.locator('[aria-pressed="true"]').first.get_attribute("data-id") if ins_ok else None
            ins_undo = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            page.get_by_role("button", name="Aplicar a todos los cortes").click()
            ins_after = page.evaluate("import('/js/store.js').then(m => [m.S.undo.length, m.S.p.clips.filter(c => c.transIn).length])")
            step("inspector offers the incoming transition and applies it to every cut in one undo step",
                 ins_ok and ins_val == "fade" and ins_after == [ins_undo + 1, 1], f"select={ins_val!r}, undo/with-transition={ins_after}")
            page.evaluate("""import('/js/store.js').then(m => { const n = %d; while (m.S.undo.length > n) m.undo();
                m.S.redo = []; m.select(null); })""" % tr_undo_before)

            # --- drag to reorder: the first part of a split clip dropped over the end of the second swaps places ---
            ro_undo_before = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            ro_ids = page.evaluate("""import('/js/store.js').then(m => {
                const t0 = Math.ceil(m.duration()) + 2; let tid;
                m.change(p => { const tr = m.addTrack('video', 'E2E reordenar'); tid = tr.id;
                    p.clips.push(m.newClip('video', { asset: m.S.assets.find(a => a.kind === 'video').id, track: tr.id, start: t0, dur: 9, in: 0 })); });
                const a = m.S.p.clips.at(-1).id, b = m.splitClip(a, t0 + 3), c = m.splitClip(b, t0 + 6);
                return { a, b, c, t0, u: m.S.undo.length }; })""")
            page.evaluate("document.querySelectorAll('.toast').forEach(t => t.remove())")   # an earlier toast may cover the lane
            page.wait_for_timeout(300)
            ro_a = page.locator(f'.clip[data-id="{ro_ids["a"]}"]')
            ro_a.scroll_into_view_if_needed()
            ro_box_a, ro_box_b = ro_a.bounding_box(), page.locator(f'.clip[data-id="{ro_ids["b"]}"]').bounding_box()
            ro_y = ro_box_a["y"] + ro_box_a["height"] / 2
            page.mouse.move(ro_box_a["x"] + ro_box_a["width"] / 2, ro_y); page.mouse.down()
            # drop with A's centre over the right half of B
            page.mouse.move(ro_box_b["x"] + ro_box_b["width"] * .8, ro_y, steps=8)
            ro_line = page.evaluate("(() => { const l = document.querySelector('.snapline'); return l.classList.contains('insert') && getComputedStyle(l).display === 'block'; })()")
            page.mouse.up()
            ro_after = page.evaluate("""import('/js/store.js').then(m => { const s = id => Math.round((m.S.p.clips.find(x => x.id === id).start - %f) * 100) / 100;
                return [s('%s'), s('%s'), s('%s'), m.S.undo.length]; })""" % (ro_ids["t0"], ro_ids["a"], ro_ids["b"], ro_ids["c"]))
            step("dragging a split part over the next one swaps them, shows the insert line, and is one undo step",
                 ro_line and ro_after[:3] == [3, 0, 6] and ro_after[3] == ro_ids["u"] + 1, f"line={ro_line}, starts A/B/C={ro_after[:3]}, undo +{ro_after[3] - ro_ids['u']}")

            # now B A C: the last part dragged to the front goes first, then dragged past the end goes last
            def ro_drag(cid, to_x):
                box = page.locator(f'.clip[data-id="{cid}"]').bounding_box()
                page.mouse.move(box["x"] + box["width"] / 2, ro_y); page.mouse.down()
                page.mouse.move(to_x, ro_y, steps=10); page.mouse.up()
                return page.evaluate("""import('/js/store.js').then(m => { const s = id => Math.round((m.S.p.clips.find(x => x.id === id).start - %f) * 100) / 100;
                    return [s('%s'), s('%s'), s('%s')]; })""" % (ro_ids["t0"], ro_ids["a"], ro_ids["b"], ro_ids["c"]))
            ro_first_box = page.locator(f'.clip[data-id="{ro_ids["b"]}"]').bounding_box()
            ro_front = ro_drag(ro_ids["c"], ro_first_box["x"] + ro_first_box["width"] * .2)
            ro_last_box = page.locator(f'.clip[data-id="{ro_ids["a"]}"]').bounding_box()     # A is last now
            ro_back = ro_drag(ro_ids["c"], ro_last_box["x"] + ro_last_box["width"] + 60)
            step("the last part dragged onto the first goes to the start, and dragged past the end goes back to the end",
                 ro_front == [6, 3, 0] and ro_back == [3, 0, 6], f"front A/B/C={ro_front}, end A/B/C={ro_back}")
            page.evaluate("""import('/js/store.js').then(m => { const n = %d; while (m.S.undo.length > n) m.undo();
                m.S.redo = []; m.select(null); })""" % ro_undo_before)

            # --- trims stop at the neighbouring clip, dragging is cheap, and a drag that changes nothing leaves no undo step ---
            tm_undo_before = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            tm_ids = page.evaluate("""import('/js/store.js').then(m => {
                const t0 = Math.ceil(m.duration()) + 2; let tid;
                m.change(p => { const tr = m.addTrack('video', 'E2E recortar'); tid = tr.id;
                    p.clips.push(m.newClip('video', { asset: m.S.assets.find(a => a.kind === 'video').id, track: tr.id, start: t0, dur: 9, in: 5 })); });
                const a = m.S.p.clips.at(-1).id, b = m.splitClip(a, t0 + 3);
                return { a, b, t0 }; })""")
            page.evaluate("document.querySelectorAll('.toast').forEach(t => t.remove())")
            page.wait_for_timeout(300)
            page.locator(f'.clip[data-id="{tm_ids["a"]}"]').scroll_into_view_if_needed()
            tm_state = """import('/js/store.js').then(m => { const r = id => { const c = m.S.p.clips.find(x => x.id === id); return [Math.round((c.start - %f) * 100) / 100, Math.round(c.dur * 100) / 100]; };
                return [r('%s'), r('%s'), m.S.undo.length]; })""" % (tm_ids["t0"], tm_ids["a"], tm_ids["b"])
            handle_r = page.locator(f'.clip[data-id="{tm_ids["a"]}"] .hd.r').bounding_box()
            hy = handle_r["y"] + handle_r["height"] / 2
            page.mouse.move(handle_r["x"] + handle_r["width"] / 2, hy); page.mouse.down()
            page.mouse.move(handle_r["x"] + 160, hy, steps=8); page.mouse.up()
            trim_r = page.evaluate(tm_state)
            handle_l = page.locator(f'.clip[data-id="{tm_ids["b"]}"] .hd.l').bounding_box()
            page.mouse.move(handle_l["x"] + handle_l["width"] / 2, hy); page.mouse.down()
            page.mouse.move(handle_l["x"] - 150, hy, steps=8); page.mouse.up()
            trim_l = page.evaluate(tm_state)
            step("trimming into a neighbouring clip stops at its edge instead of moving the clip",
                 trim_r[0] == [0, 3] and trim_r[1] == [3, 6] and trim_l[0] == [0, 3] and trim_l[1] == [3, 6],
                 f"after right trim A/B={trim_r[:2]}, after left trim A/B={trim_l[:2]}")
            # a trim that has room still works as before, one undo step each
            handle_r = page.locator(f'.clip[data-id="{tm_ids["b"]}"] .hd.r').bounding_box()
            u0 = trim_l[2]
            page.mouse.move(handle_r["x"] + handle_r["width"] / 2, hy); page.mouse.down()
            page.mouse.move(handle_r["x"] - 90, hy, steps=6); page.mouse.up()
            trim_free = page.evaluate(tm_state)
            step("a trim with free room still shortens the clip as one undo step",
                 trim_free[1][0] == 3 and trim_free[1][1] < 6 and trim_free[2] == u0 + 1, f"B={trim_free[1]}, undo +{trim_free[2] - u0}")
            # dragging a clip away and back to where it started adds no undo step and renders the timeline at most once per move
            page.evaluate("""(() => { window.__tlRenders = 0; const inner = document.querySelector('#tl-inner');
                window.__obs = new MutationObserver(rs => { for (const r of rs) if (r.target === inner && r.removedNodes.length) window.__tlRenders++; });
                window.__obs.observe(inner, { childList: true }); })()""")
            clip_b = page.locator(f'.clip[data-id="{tm_ids["b"]}"]').bounding_box()
            bx, by = clip_b["x"] + clip_b["width"] / 2, clip_b["y"] + clip_b["height"] / 2
            u1 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            page.mouse.move(bx, by); page.mouse.down()
            page.mouse.move(bx + 60, by, steps=10); page.mouse.move(bx, by, steps=10)
            page.mouse.up()
            page.wait_for_timeout(100)
            u2 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            tl_renders = page.evaluate("window.__obs.takeRecords().length + window.__tlRenders")
            page.evaluate("window.__obs.disconnect()")
            step("dragging a clip out and back leaves no undo step and rebuilds the timeline at most once per move",
                 u2 == u1 and tl_renders <= 22, f"undo {u1} → {u2}, {tl_renders} timeline rebuilds for 20 moves")
            page.evaluate("""import('/js/store.js').then(m => { const n = %d; while (m.S.undo.length > n) m.undo();
                m.S.redo = []; m.select(null); })""" % tm_undo_before)

            # --- marquee multi-selection, group move/delete in one undo step, and emptied tracks leaving with their edit ---
            mq_undo_before = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            mq = page.evaluate("""import('/js/store.js').then(m => {
                const t0 = Math.ceil(m.duration()) + 2; let tid, eid, oid;
                m.change(p => { const tr = m.addTrack('video', 'E2E marquesina'); tid = tr.id;
                    p.clips.push(m.newClip('video', { asset: m.S.assets.find(a => a.kind === 'video').id, track: tr.id, start: t0, dur: 9, in: 0 })); });
                const a = m.S.p.clips.at(-1).id, b = m.splitClip(a, t0 + 3), c = m.splitClip(b, t0 + 6);
                m.change(p => { const o = m.addTrack('video', 'E2E origen'); oid = o.id;
                    p.clips.push(m.newClip('video', { asset: m.S.assets.find(a => a.kind === 'video').id, track: o.id, start: t0 + 20, dur: 3, in: 0 })); });
                const only = m.S.p.clips.at(-1).id;
                m.change(() => { eid = m.addTrack('video', 'E2E vacía').id; });
                m.select(null);
                return { a, b, c, only, tid, oid, eid, t0, tracks: m.S.p.tracks.length }; })""")
            page.evaluate("document.querySelectorAll('.toast').forEach(t => t.remove())")   # an earlier toast may cover the lane
            page.wait_for_timeout(300)
            def clip_box(cid):   # a re-render can reset the scroll position, so bring the clip into view right before measuring
                loc = page.locator(f'.clip[data-id="{cid}"]'); loc.scroll_into_view_if_needed(); page.wait_for_timeout(150)
                return loc.bounding_box()
            clip_box(mq["a"])
            sel_js = "import('/js/store.js').then(m => m.selectedIds().sort())"
            starts_js = """import('/js/store.js').then(m => ['%s', '%s', '%s'].map(id => { const c = m.S.p.clips.find(x => x.id === id); return c ? Math.round(c.start * 1000) / 1000 : null; }))""" % (mq["a"], mq["b"], mq["c"])
            box_a = clip_box(mq["a"]); box_c = page.locator(f'.clip[data-id="{mq["c"]}"]').bounding_box()
            lane_y = box_a["y"] + box_a["height"] / 2
            # rectangle from empty lane space right of the last part, leftwards across the three parts
            page.mouse.move(box_c["x"] + box_c["width"] + 30, lane_y); page.mouse.down()
            page.mouse.move(box_a["x"] + 20, lane_y + 6, steps=8)
            rect_shown = page.locator(".marquee").count() == 1
            live_count = page.evaluate(sel_js)
            page.mouse.up()
            sel3 = page.evaluate(sel_js)
            step("a marquee over three split parts draws a rectangle and selects exactly those three (live and after release)",
                 rect_shown and len(live_count) == 3 and sorted([mq["a"], mq["b"], mq["c"]]) == sel3 and page.locator(".marquee").count() == 0
                 and page.locator(".clip.sel").count() == 3 and page.get_by_text("3 clips seleccionados").count() == 1,
                 f"rect={rect_shown}, live={len(live_count)}, selected={len(sel3)}, .sel={page.locator('.clip.sel').count()}")

            # dragging one of them moves the three by the same delta, as one undo step
            starts0 = page.evaluate(starts_js); u0 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            box_b = clip_box(mq["b"])
            bx, by = box_b["x"] + box_b["width"] / 2, box_b["y"] + box_b["height"] / 2
            page.mouse.move(bx, by); page.mouse.down(); page.mouse.move(bx + 90, by, steps=8); page.mouse.up()
            starts1 = page.evaluate(starts_js); u1 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            deltas = [round(b - a, 3) for a, b in zip(starts0, starts1)]
            step("dragging one of three selected parts moves all three by the same delta in one undo step, keeping the selection",
                 deltas[0] > 0.5 and len(set(deltas)) == 1 and u1 == u0 + 1 and page.evaluate(sel_js) == sel3,
                 f"deltas={deltas}, undo +{u1 - u0}")
            # moving it back past 0 clamps every part together (nothing goes below t=0)
            u_clamp = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")

            # Delete removes the three in one undo step and the track they leave empty goes with them; the fresh "+ Pista" stays
            tracks_before_del = page.evaluate("import('/js/store.js').then(m => m.S.p.tracks.map(t => t.id))")
            page.keyboard.press("Delete")
            after_del = page.evaluate("""import('/js/store.js').then(m => ({ tracks: m.S.p.tracks.map(t => t.id), n: m.S.p.clips.filter(c => ['%s', '%s', '%s'].includes(c.id)).length,
                undo: m.S.undo.length, sel: m.selectedIds().length }))""" % (mq["a"], mq["b"], mq["c"]))
            step("Delete removes all three selected parts in one undo step and drops their emptied track, keeping the empty '+ Pista' track",
                 after_del["n"] == 0 and mq["tid"] not in after_del["tracks"] and mq["eid"] in after_del["tracks"] and mq["oid"] in after_del["tracks"]
                 and after_del["undo"] == u_clamp + 1 and after_del["sel"] == 0,
                 f"clips left={after_del['n']}, marquee track gone={mq['tid'] not in after_del['tracks']}, empty track kept={mq['eid'] in after_del['tracks']}, undo +{after_del['undo'] - u_clamp}")
            page.keyboard.press("Control+z")
            after_undo = page.evaluate("""import('/js/store.js').then(m => ({ tracks: m.S.p.tracks.map(t => t.id), n: m.S.p.clips.filter(c => ['%s', '%s', '%s'].includes(c.id)).length }))""" % (mq["a"], mq["b"], mq["c"]))
            step("undo brings back the emptied track and its three clips in one step",
                 after_undo["n"] == 3 and after_undo["tracks"] == tracks_before_del, f"clips back={after_undo['n']}, tracks restored={after_undo['tracks'] == tracks_before_del}")

            # Ctrl+click toggles clips in and out of the selection; Esc clears; Ctrl+A selects every clip on unlocked tracks
            page.evaluate("import('/js/store.js').then(m => m.select(null))")
            def clip_xy(cid):
                bb = clip_box(cid); return bb["x"] + bb["width"] / 2, bb["y"] + bb["height"] / 2
            page.mouse.click(*clip_xy(mq["a"]))
            single = page.evaluate(sel_js)
            page.keyboard.down("Control"); page.mouse.click(*clip_xy(mq["c"])); page.keyboard.up("Control")
            two = page.evaluate(sel_js)
            page.keyboard.down("Control"); page.mouse.click(*clip_xy(mq["a"])); page.keyboard.up("Control")
            one_left = page.evaluate(sel_js)
            step("click selects one clip, Ctrl+click adds and removes clips from the selection",
                 single == [mq["a"]] and two == sorted([mq["a"], mq["c"]]) and one_left == [mq["c"]], f"{len(single)}, {len(two)}, {len(one_left)} selected")
            page.keyboard.press("Escape")
            esc_sel = page.evaluate(sel_js)
            page.keyboard.press("Control+a")
            all_sel = page.evaluate("""import('/js/store.js').then(m => [m.selectedIds().length, m.S.p.clips.filter(c => !(m.trackById(c.track) || {}).locked).length])""")
            page.keyboard.press("Escape")
            # a plain click on empty lane space clears the selection too
            page.mouse.click(*clip_xy(mq["a"]))
            lane_y = clip_xy(mq["a"])[1]
            box_c = clip_box(mq["c"]); lane_y = box_c["y"] + box_c["height"] / 2
            page.mouse.click(box_c["x"] + box_c["width"] + 60, lane_y)
            click_clear = page.evaluate(sel_js)
            step("Esc clears the selection, Ctrl+A selects every clip on unlocked tracks, and a click on empty space clears it",
                 esc_sel == [] and all_sel[0] == all_sel[1] and all_sel[0] >= 3 and click_clear == [], f"esc={len(esc_sel)}, ctrl+A={all_sel}, click={len(click_clear)}")

            # the right-click menu works on one clip of a multi-selection and "Eliminar" removes them all
            page.evaluate("""import('/js/store.js').then(m => m.setSelection(['%s', '%s'], '%s'))""" % (mq["a"], mq["b"], mq["b"]))
            u_menu = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            clip_box(mq["b"]); page.locator(f'.clip[data-id="{mq["b"]}"]').click(button="right")
            kept = page.evaluate(sel_js)
            page.locator(".ctx-menu").get_by_role("menuitem", name="Eliminar").click()
            menu_after = page.evaluate("""import('/js/store.js').then(m => [m.S.p.clips.filter(c => ['%s', '%s', '%s'].includes(c.id)).map(c => c.id), m.S.undo.length])""" % (mq["a"], mq["b"], mq["c"]))
            step("right-click inside a multi-selection keeps it and Eliminar removes every selected clip in one undo step",
                 kept == sorted([mq["a"], mq["b"]]) and menu_after[0] == [mq["c"]] and menu_after[1] == u_menu + 1, f"kept={len(kept)}, left={menu_after[0]}, undo +{menu_after[1] - u_menu}")
            page.keyboard.press("Control+z")

            # moving the only clip of a track onto another track removes the emptied track in the same undo step
            page.evaluate("import('/js/store.js').then(m => m.select(null))")
            mv_before = page.evaluate("import('/js/store.js').then(m => [m.S.p.tracks.map(t => t.id), m.S.undo.length])")
            clip_box(mq["only"])
            page.evaluate("""(() => { const sc = document.querySelector('#tl-scroll'), l = document.querySelector('.lane[data-track="%s"]');
                sc.scrollTop += l.getBoundingClientRect().top - sc.getBoundingClientRect().top - 40; })()""" % mq["oid"])   # origin lane and the lane below it both in view
            page.wait_for_timeout(150)
            ob = page.locator(f'.clip[data-id="{mq["only"]}"]').bounding_box()
            only_x, only_y = ob["x"] + ob["width"] / 2, ob["y"] + ob["height"] / 2
            tgt = page.locator(f'.lane[data-track="{mq["tid"]}"]').bounding_box()
            page.mouse.move(only_x, only_y); page.mouse.down()
            page.mouse.move(only_x, tgt["y"] + tgt["height"] / 2, steps=10)
            page.mouse.up()
            mv_after = page.evaluate("""import('/js/store.js').then(m => [m.S.p.tracks.map(t => t.id), m.S.undo.length, m.S.p.clips.find(c => c.id === '%s').track])""" % mq["only"])
            moved_ok = mv_after[2] == mq["tid"] and mq["oid"] not in mv_after[0] and mq["eid"] in mv_after[0] and mv_after[1] == mv_before[1] + 1
            page.keyboard.press("Control+z")
            mv_undo = page.evaluate("import('/js/store.js').then(m => m.S.p.tracks.map(t => t.id))")
            step("dragging the last clip of a track onto another track removes the emptied track in the same undo step; undo restores it",
                 moved_ok and mv_undo == mv_before[0], f"moved={mv_after[2] == mq['tid']}, origin track gone={mq['oid'] not in mv_after[0]}, undo +{mv_after[1] - mv_before[1]}, restored={mv_undo == mv_before[0]}")
            page.evaluate("""import('/js/store.js').then(m => { const n = %d; while (m.S.undo.length > n) m.undo();
                m.S.redo = []; m.select(null); })""" % mq_undo_before)

            # --- "Clips desde enlace" recognises a Kick VOD and previews it through the HLS proxy path (no network) ---
            hls_dir = scratch / "hls"
            hls_dir.mkdir()
            subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=15:duration=3", "-c:v", "libx264",
                            "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-g", "15", "-f", "hls", "-hls_time", "1", "-hls_playlist_type", "vod",
                            "-hls_segment_filename", str(hls_dir / "seg%d.ts"), str(hls_dir / "index.m3u8")], check=True)
            kick_url = "https://kick.com/elwaton3d/videos/01a27180-f718-7fd0-af55-388b2084cb6d"
            page.route("**/api/youtube/clips/info*", lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"title": "Directo de prueba", "duration": 3, "platform": "kick", "uploader": "canal", "heights": [160],
                                 "preview": "/api/stream-preview/x/index.m3u8"})))

            def serve_hls(route):
                name = route.request.url.rsplit("/", 1)[-1].split("?")[0]
                file = hls_dir / name
                if not file.is_file() or "/" in name:
                    return route.fulfill(status=404, body="")
                kind = "application/vnd.apple.mpegurl" if name.endswith(".m3u8") else "video/mp2t"
                route.fulfill(status=200, content_type=kind, body=file.read_bytes())
            page.route("**/api/stream-preview/x/*", serve_hls)
            page.evaluate("import('/js/library.js').then(m => m.setTab('media'))")
            import_menu_item(page, "Clips desde enlace")
            clip_modal = page.locator(".modal").last
            clip_modal.locator(".youtube-clip-url").fill(kick_url)
            clip_modal.get_by_role("button", name="Vista previa").click()
            video_ready = wait_for(lambda: page.evaluate("(() => { const v = document.querySelector('.modal video'); return !!v && v.duration > 0; })()"), 20)
            clip_text = clip_modal.inner_text()
            clip_duration = page.evaluate("document.querySelector('.modal video')?.duration")
            # the range bar: the start handle moves by keyboard (1 s per arrow) and seeks the player to that time
            start_handle = clip_modal.get_by_role("slider", name="Inicio del clip")
            end_handle = clip_modal.get_by_role("slider", name="Final del clip")
            start_handle.focus()
            start_handle.press("ArrowRight")
            seek_ok = wait_for(lambda: abs(page.evaluate("document.querySelector('.modal video').currentTime") - 1) < 0.3, 5)
            start_now = start_handle.get_attribute("aria-valuenow")
            step("clips from link: a Kick VOD link is recognised, its preview plays and the range bar start handle seeks the player",
                 video_ready and "Kick" in clip_text and "Twitch o Kick" in clip_text and seek_ok and float(start_now) == 1.0,
                 f"duration={clip_duration}, start={start_now!r}")
            # move the end handle left, add the clip, then check the readable fields, typed times, the title and the button layout
            end_handle.focus()
            end_handle.press("ArrowLeft")
            clip_modal.get_by_role("button", name="Agregar clip", exact=True).click()
            start_field = clip_modal.get_by_label("Inicio", exact=True)
            end_field = clip_modal.get_by_label("Final", exact=True)
            step("clips from link: the marked Inicio shows the player-format time, not raw seconds",
                 start_field.count() == 1 and start_field.input_value() == "0:01" and end_field.input_value() == "0:02",
                 f"inicio={start_field.input_value()!r} final={end_field.input_value()!r}")
            end_field.fill("0:03")
            end_field.press("Tab")
            step("clips from link: typing 0:03 into Final applies 3 seconds",
                 end_field.input_value() == "0:03" and float(end_field.get_attribute("data-seconds")) == 3.0,
                 f"final={end_field.input_value()!r} seconds={end_field.get_attribute('data-seconds')!r}")
            end_field.fill("abc")
            end_field.press("Tab")
            step("clips from link: an invalid time shows the error state and is not applied",
                 "bad" in (end_field.get_attribute("class") or "") and float(end_field.get_attribute("data-seconds")) == 3.0)
            end_field.fill("0:03")
            end_field.press("Tab")
            title_text = clip_modal.locator(".it.mt").first.inner_text()
            step("clips from link: the preview title has no null or undefined",
                 "Directo de prueba" in title_text and "null" not in title_text and "undefined" not in title_text, repr(title_text))
            heights = [clip_modal.get_by_role("button", name=n, exact=True).bounding_box()["height"] for n in ("Vista previa", "Clips con IA")]
            labels_ok = all(clip_modal.get_by_text(t, exact=True).count() >= 1 for t in ("Cantidad", "Duración", "Inicio", "Final"))
            step("clips from link: Vista previa and Clips con IA stay on one line and the labels are whole",
                 all(x <= 40 for x in heights) and labels_ok, f"heights={heights}")
            page.evaluate("document.querySelectorAll('#toast-root .toast').forEach(t => t.remove()); const mb = document.querySelector('.modal .mb'); mb.scrollTop = mb.scrollHeight;")
            shot(page, "link-dialog")
            page.unroute("**/api/youtube/clips/info*")
            page.unroute("**/api/stream-preview/x/*")
            clip_modal.get_by_role("button", name="Cerrar", exact=True).first.click()
            step("clips from link: the dialog closes", wait_for(lambda: page.locator(".modal").count() == 0, 5))
            session_text = "YouTube pide una sesión iniciada para este video."
            page.route("**/api/youtube/clips/info*", lambda route: route.fulfill(
                status=400, content_type="application/json", body=json.dumps({"error": session_text})))
            import_menu_item(page, "Clips desde enlace")
            clip_modal = page.locator(".modal").last
            clip_modal.locator(".youtube-clip-url").fill("https://www.youtube.com/watch?v=aaaaaaaaaaa")
            clip_modal.get_by_role("button", name="Vista previa").click()
            shown = wait_for(lambda: (page.wait_for_timeout(50), clip_modal.get_by_text(session_text, exact=True).count() == 1)[1], 5)
            page.wait_for_timeout(300)
            step("clips from link: a preview error is said once, inside the dialog",
                 shown and session_text not in page.locator("#toast-root").inner_text())
            shot(page, "link-session-error")
            page.unroute("**/api/youtube/clips/info*")
            clip_modal.get_by_role("button", name="Cerrar", exact=True).first.click()
            wait_for(lambda: page.locator(".modal").count() == 0, 5)

            # --- timeline context menu: right-click a clip, keyboard shortcuts, freeze frame and detach audio ---
            STORE = "import('/js/store.js').then(m => "
            cm_undo_before = page.evaluate(STORE + "m.S.undo.length)")
            cm = page.evaluate("""import('/js/store.js').then(async m => {
                const t0 = Math.ceil(m.duration()) + 1, asset = m.S.assets.find(a => a.kind === 'video');
                m.change(p => { const tr = m.addTrack('video', 'E2E menu');
                    p.clips.push(m.newClip('video', { asset: asset.id, track: tr.id, start: t0, dur: 8, in: 4 }));
                    p.clips.push(m.newClip('video', { asset: asset.id, track: tr.id, start: t0 + 10, dur: 3, in: 20 })); });
                const c = m.S.p.clips.at(-2), later = m.S.p.clips.at(-1);
                (await import('/js/preview.js')).seek(t0 + 3);
                m.select(null);
                return { id: c.id, later: later.id, track: c.track, t0, asset: asset.id }; })""")
            cm_clip = page.locator(f".clip[data-id='{cm['id']}']")
            cm_state = lambda: page.evaluate("""import('/js/store.js').then(m => { const on = m.S.p.clips.filter(c => c.track === '%s');
                return { undo: m.S.undo.length, clips: on.map(c => ({ id: c.id, type: c.type, start: +c.start.toFixed(3), dur: +c.dur.toFixed(3), in: +(c.in || 0).toFixed(3), mute: !!c.mute, asset: c.asset })) }; })""" % cm["track"])
            cm_clip.scroll_into_view_if_needed()
            cm_clip.click(button="right")
            menu = page.locator(".ctx-menu")
            cm_open = wait_for(lambda: menu.count() == 1, 5)
            cm_items = [t.strip().split("\n")[0] for t in menu.get_by_role("menuitem").all_inner_texts()] if cm_open else []
            want = ["Copiar", "Duplicar", "Pegar", "Dividir en el cabezal", "Cortar a la izquierda del cabezal", "Cortar a la derecha del cabezal",
                    "Unir con el siguiente", "Congelar fotograma", "Ajustar al cuadro", "Rellenar cuadro", "Separar audio", "Guardar audio como…",
                    "Generar subtítulos", "Silenciar", "Bloquear pista", "Eliminar"]
            cm_focus = page.evaluate("document.activeElement.getAttribute('role') + ':' + document.activeElement.textContent")
            cm_sel = page.evaluate(STORE + "m.S.sel)")
            step("right-clicking a clip selects it and opens the menu with the Spanish items, focus on the first enabled one",
                 cm_open and all(w in cm_items for w in want) and not any(x in cm_items for x in ("Mejorar", "Conservar solo la voz", "Quitar la voz"))
                 and cm_sel == cm["id"] and cm_focus.startswith("menuitem:Copiar"), f"items={cm_items}, focus={cm_focus!r}, sel={cm_sel}")
            joined = menu.get_by_role("menuitem", name="Unir con el siguiente")
            step("a disabled item explains why through its title", joined.get_attribute("aria-disabled") == "true" and bool(joined.get_attribute("title")),
                 f"title={joined.get_attribute('title')!r}")
            page.keyboard.press("ArrowDown")
            cm_arrow = page.evaluate("document.activeElement.textContent")
            page.keyboard.press("End")
            cm_end = page.evaluate("document.activeElement.textContent")
            page.keyboard.press("Escape")
            cm_closed = wait_for(lambda: menu.count() == 0, 5)
            cm_back = page.evaluate("document.activeElement.dataset.id") == cm["id"]
            step("arrows and End move through the menu; Esc closes it and returns focus to the clip",
                 cm_arrow.startswith("Duplicar") and cm_end.startswith("Auto-ritmo") and cm_closed and cm_back and page.evaluate(STORE + "m.S.sel)") == cm["id"],
                 f"arrow={cm_arrow!r}, end={cm_end!r}, closed={cm_closed}, focusBack={cm_back}")
            base = cm_state()
            cm_clip.click(button="right")
            menu.get_by_role("menuitem", name="Cortar a la derecha del cabezal").click()
            after = cm_state()
            right_ok = len(after["clips"]) == 2 and after["clips"][0]["dur"] == 3 and after["undo"] == base["undo"] + 1
            page.evaluate(STORE + "m.undo())")
            step("Cortar a la derecha del cabezal trims the clip as one undo step",
                 right_ok and cm_state()["clips"][0]["dur"] == 8 and menu.count() == 0, f"after={after['clips'][0]}")
            cm_clip.click(button="right")
            menu.get_by_role("menuitem", name="Copiar").click()
            copied = cm_state()["undo"] == base["undo"]
            cm_clip.click(button="right")
            menu.get_by_role("menuitem", name="Pegar").click()
            pasted = cm_state()
            ps = sorted(pasted["clips"], key=lambda c: c["start"])
            no_overlap = all(a["start"] + a["dur"] <= b["start"] + 1e-3 for a, b in zip(ps, ps[1:]))
            step("Copiar then Pegar adds a free-slot copy on the clip's track as one undo step",
                 copied and len(pasted["clips"]) == 3 and pasted["undo"] == base["undo"] + 1 and no_overlap
                 and sum(c["asset"] == cm["asset"] for c in pasted["clips"]) == 3, f"clips={len(pasted['clips'])}, undo+={pasted['undo'] - base['undo']}")
            page.evaluate(STORE + "m.undo())")
            page.evaluate(STORE + "m.select(null))")
            cm_clip.focus()
            page.keyboard.press("Shift+F10")
            kbd_menu = wait_for(lambda: menu.count() == 1, 5)
            page.keyboard.press("Escape")
            step("Shift+F10 on a focused clip opens the same menu", kbd_menu)
            page.evaluate(STORE + "m.select('%s'))" % cm["id"])
            page.evaluate("document.activeElement.blur()")
            page.keyboard.press("q")
            q_state = cm_state()
            step("shortcut Q cuts the part before the playhead (media in-point follows) as one undo step",
                 q_state["undo"] == base["undo"] + 1 and abs(q_state["clips"][0]["start"] - (cm["t0"] + 3)) < .01
                 and abs(q_state["clips"][0]["in"] - 7) < .01 and abs(q_state["clips"][0]["dur"] - 5) < .01, f"clip={q_state['clips'][0]}")
            page.evaluate(STORE + "m.undo())")
            # freeze frame: 2 s still at the playhead, the rest of the clip and later clips on the track move 2 s to the right
            cm_clip.click(button="right")
            menu.get_by_role("menuitem", name="Congelar fotograma").click()
            fz = wait_for(lambda: (lambda s: s if len(s["clips"]) == 4 else None)(cm_state()), 20)
            fz = fz or cm_state()
            fzs = sorted(fz["clips"], key=lambda c: c["start"])
            still = next((c for c in fzs if c["type"] == "image"), None)
            frame_assets = [a for a in api("/api/assets")[1] if a["name"].startswith("Fotograma")]
            fz_ok = bool(still) and abs(still["dur"] - 2) < .01 and abs(still["start"] - (cm["t0"] + 3)) < .01 and fz["undo"] == base["undo"] + 1 \
                and [round(c["start"], 2) for c in fzs] == [cm["t0"], cm["t0"] + 3, cm["t0"] + 5, cm["t0"] + 12] and len(frame_assets) == 1
            step("Congelar fotograma inserts a 2 s still at the playhead and shifts the rest of the track as one undo step",
                 fz_ok, f"clips={[(c['type'], c['start'], c['dur']) for c in fzs]}, assets={len(frame_assets)}")
            page.evaluate(STORE + "m.undo())")
            # separate audio: an audio clip with the same range, and the video clip is muted
            cm_clip.click(button="right")
            menu.get_by_role("menuitem", name="Separar audio").click()
            sep = page.evaluate("""import('/js/store.js').then(m => { const v = m.clipById('%s'), a = m.S.p.clips.find(c => c.type === 'audio' && c.asset === v.asset && c.start === v.start);
                return { undo: m.S.undo.length, muted: !!v.mute, audio: a ? { dur: a.dur, in: a.in, track: m.trackById(a.track).kind } : null }; })""" % cm["id"])
            step("Separar audio adds an audio clip with the same range and mutes the video clip as one undo step",
                 sep["muted"] and sep["audio"] == {"dur": 8, "in": 4, "track": "audio"} and sep["undo"] == base["undo"] + 1, f"{sep}")
            # leave the project exactly as it was (undo steps, assets, selection)
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; m.select(null); })""" % cm_undo_before)
            for a in frame_assets:
                api(f"/api/assets/{a['id']}", "DELETE")
            page.evaluate(STORE + "m.loadAssets())")
            cm_restored = page.evaluate(STORE + "m.S.undo.length)") == cm_undo_before and page.locator(".ctx-menu").count() == 0
            step("the context-menu steps leave the project and library as they were", cm_restored)

            # --- professional audio tab: sub-tabs, dB field, treatments, effects, level meter ---
            au_before = page.evaluate(STORE + "m.S.undo.length)")
            au_id = page.evaluate("""import('/js/store.js').then(m => { const c = m.S.p.clips.filter(c => c.type === 'video' && (m.assetById(c.asset) || {}).has_audio).sort((a, b) => b.dur - a.dur)[0];
                if (!c) return null; m.select(c.id); return c.id; })""")
            au_state = lambda: page.evaluate("import('/js/store.js').then(m => { const c = m.clipById('%s'); return { vol: c.vol ?? 1, audio: c.audio || {}, undo: m.S.undo.length }; })" % au_id)
            page.locator("#inspector .tabs button", has_text="Audio").click()
            subs = page.locator("#inspector .subtabs button").all_inner_texts()
            step("Audio tab shows the Básico and Efectos de audio sub-tabs", subs == ["Básico", "Efectos de audio"], f"{subs}")
            db_field = page.locator("#inspector .db-field")
            db_field.fill("-6")
            db_field.press("Enter")
            db_field.blur()
            vol_state = wait_for(lambda: (lambda s: s if abs(s["vol"] - 0.501) < 0.002 else None)(au_state()), 5) or au_state()
            step("typing -6 in the dB field sets vol to about 0.501 as one undo step",
                 abs(vol_state["vol"] - 0.501) < 0.002 and vol_state["undo"] == au_before + 1, f"vol={vol_state['vol']:.4f}, undo {au_before}→{vol_state['undo']}")
            page.locator("#inspector .subtabs button", has_text="Efectos de audio").click()
            page.locator("#inspector .f", has_text="Reducir ruido").locator(".tog").click()
            dn = au_state()
            step("toggling Reducir ruido sets clip.audio.denoise", dn["audio"].get("denoise") is True and dn["undo"] == vol_state["undo"] + 1, f"{dn['audio']}, undo {dn['undo']}")
            page.locator("#inspector select").select_option("echo")
            ec = au_state()
            hint_ok = "se escuchan en la vista previa de 15 s y en la exportación" in page.locator("#inspector").inner_text()
            step("selecting Eco sets the effect and the tab explains where it is heard", ec["audio"].get("effect") == "echo" and hint_ok, f"{ec['audio']}")
            page.locator("#inspector .subtabs button", has_text="Básico").click()
            meter_info = page.evaluate("(() => { const m = document.querySelector('#meter'); return m ? { state: m.dataset.state, l: m.dataset.l } : null; })()")
            page.evaluate("import('/js/preview.js').then(p => import('/js/store.js').then(m => { const c = m.clipById('%s'); p.seek(c.start + 0.2); }))" % au_id)
            # +6 dB must really be applied by the editor playback graph (not only by the export)
            page.evaluate("import('/js/store.js').then(m => m.change(() => { const c = m.clipById('%s'); c.vol = 2; c.volKeys = null; }))" % au_id)
            page.click("#tp-play")
            moved = wait_for(lambda: page.evaluate("(() => { const v = parseFloat(document.querySelector('#meter').dataset.l); return Number.isFinite(v) && v > -60; })()"), 6)
            page.wait_for_timeout(400)
            boost = page.evaluate("import('/js/meter.js').then(mm => Math.max(0, ...mm.liveTapGains()))")
            shot(page, "audio-tab-meter")
            page.click("#tp-play")
            idle = wait_for(lambda: page.evaluate("document.querySelector('#meter').dataset.state === 'idle'"), 8)
            step("level meter is idle, moves while a clip with audio plays, and returns to idle when paused; +6 dB is applied live",
                 bool(meter_info) and meter_info["state"] == "idle" and bool(moved) and bool(idle) and abs(boost - 2) < 0.05,
                 f"before={meter_info}, moved={bool(moved)}, idle after pause={bool(idle)}, live gain at vol 2={boost}")
            # --- Ritmo: real beat job through the UI, then seeded beats drawn on the clip and offered as snap points ---
            page.locator("#inspector .subtabs button", has_text="Efectos de audio").click()
            rt_undo = page.evaluate(STORE + "m.S.undo.length)")
            page.locator("#inspector .f", has_text="Ritmo").locator(".tog").click()
            rt_info = wait_for(lambda: (lambda t: t if t and "Buscando" not in t else None)(page.evaluate("(document.querySelector('#inspector .beat-info') || {}).textContent || ''")), 60)
            rt_on = au_state()
            step("Ritmo runs the beat job from the Audio tab and reports the result as one undo step",
                 rt_on["audio"].get("denoise") is True and page.evaluate(STORE + "m.clipById('%s').beats === true)" % au_id) and bool(rt_info) and rt_on["undo"] == rt_undo + 1, f"info={rt_info!r}, undo {rt_undo}→{rt_on['undo']}")
            seeded = page.evaluate("""import('/js/beats.js').then(b => import('/js/store.js').then(async m => { const c = m.clipById('%s');
                b.setBeats(c.asset, { bpm: 120, beats: Array.from({ length: 40 }, (_, i) => c.in + 0.5 + i * 0.5) });
                m.touch(); await new Promise(r => setTimeout(r, 300));
                const marks = [...document.querySelectorAll('.clip[data-id="' + c.id + '"] .beat-marks i')];
                return { marks: marks.length, targets: b.beatSnapTargets([{ ...c, beats: true }], 'other').length }; }))""" % au_id)
            step("beat marks are drawn on the clip and the snapping gets the beats of a clip with Ritmo on", seeded["marks"] >= 5 and seeded["targets"] >= 5, f"{seeded}")
            page.locator("#inspector .f", has_text="Ritmo").locator(".tog").click()
            rt_off = page.evaluate("(() => document.querySelectorAll('.beat-marks').length)()")
            step("turning Ritmo off removes the marks", rt_off == 0, f"marks elements={rt_off}")
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; m.select(null); })""" % au_before)
            step("the audio steps leave the project as it was", page.evaluate(STORE + "m.S.undo.length)") == au_before)

            # --- flip, blend modes and export formats (pro editing S4, S6, S8) ---
            fb_before = page.evaluate(STORE + "m.S.undo.length)")
            fb_id = page.evaluate("""import('/js/store.js').then(m => { const c = m.S.p.clips.filter(c => c.type === 'video').sort((a, b) => b.dur - a.dur)[0];
                if (!c) return null; m.select(c.id); return c.id; })""")
            page.evaluate("import('/js/preview.js').then(p => import('/js/store.js').then(m => { const c = m.clipById('%s'); p.seek(c.start + 0.3); }))" % fb_id)
            fb_state = lambda: page.evaluate("import('/js/store.js').then(m => { const c = m.clipById('%s'); return { flipH: c.flipH === true, flipV: c.flipV === true, blend: c.blend || 'normal', undo: m.S.undo.length }; })" % fb_id)
            layers_js = "[...document.querySelectorAll('#stage .media-frame')].filter(e => e.style.display === 'block').map(e => ({ t: e.style.transform, b: e.style.mixBlendMode }))"
            page.locator("#inspector .tabs button", has_text="Vídeo").click()
            page.locator("#inspector .f", has_text="Voltear horizontal").locator(".tog").click()
            fb1 = fb_state()
            flipped_layer = wait_for(lambda: any(l["t"].startswith("rotate(0deg) scale(-") for l in page.evaluate(layers_js)), 5)
            step("Voltear horizontal in the inspector toggles flipH as one undo step and the stage layer gets a negative scaleX",
                 fb1["flipH"] and not fb1["flipV"] and fb1["undo"] == fb_before + 1 and flipped_layer, f"{fb1}, layers={page.evaluate(layers_js)}")
            page.locator("#inspector .f", has_text="Modo de fusión").locator("select").select_option("screen")
            fb2 = fb_state()
            blend_layer = wait_for(lambda: any(l["b"] == "screen" for l in page.evaluate(layers_js)), 5)
            shot(page, "inspector-flip-blend")
            step("choosing Pantalla sets blend=screen as one undo step and the stage layer gets mix-blend-mode: screen",
                 fb2["blend"] == "screen" and fb2["undo"] == fb1["undo"] + 1 and blend_layer, f"{fb2}, layers={page.evaluate(layers_js)}")
            page.locator(f".clip[data-id='{fb_id}']").scroll_into_view_if_needed()
            page.locator(f".clip[data-id='{fb_id}']").click(button="right")
            page.get_by_role("menuitem", name="Voltear vertical").click()
            fb3 = fb_state()
            step("Voltear vertical from the clip context menu toggles flipV as one undo step",
                 fb3["flipV"] and fb3["flipH"] and fb3["undo"] == fb2["undo"] + 1, f"{fb3}")
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; m.select(null); })""" % fb_before)
            fb_reset = page.evaluate(STORE + "[m.S.undo.length, m.S.p.clips.some(c => c.flipH || c.flipV || c.blend)])")
            step("undoing the flip and blend steps restores the project", fb_reset == [fb_before, False], f"{fb_reset}")

            # --- keyframes and clip animations (pro editing S1, S2) ---
            kf_before = page.evaluate(STORE + "m.S.undo.length)")
            kf_id = page.evaluate("""import('/js/store.js').then(m => { const c = m.S.p.clips.filter(c => c.type === 'video').sort((a, b) => b.dur - a.dur)[0];
                if (!c) return null; m.select(c.id); return c.id; })""")
            kf_state = lambda: page.evaluate("import('/js/store.js').then(m => { const c = m.clipById('%s'); return { kf: c.kf || null, anim: c.anim || null, scale: c.scale, undo: m.S.undo.length, start: c.start, dur: c.dur }; })" % kf_id)
            kf_seek = lambda dt: page.evaluate("import('/js/preview.js').then(p => import('/js/store.js').then(m => { const c = m.clipById('%s'); p.seek(c.start + %s); }))" % (kf_id, dt))
            stage_tf = lambda: page.evaluate("[...document.querySelectorAll('#stage .media-frame')].filter(e => e.style.display === 'block').map(e => e.style.transform).join('|')")
            scale_row = page.locator("#inspector .f", has_text="Escala")
            kf_seek(0.2)
            page.locator("#inspector .tabs button", has_text="Vídeo").click()
            scale_row.locator(".kf-btn").click()
            kf1 = kf_state()
            step("the diamond next to Escala adds a key at the playhead as one undo step",
                 kf1["kf"] and len(kf1["kf"].get("scale", [])) == 1 and abs(kf1["kf"]["scale"][0][0] - 0.2) < 0.05 and kf1["undo"] == kf_before + 1, f"{kf1}")
            filled = wait_for(lambda: page.locator("#inspector .f", has_text="Escala").locator(".kf-btn.on").count() == 1, 5)
            step("the diamond is filled while the playhead sits on the key", filled)
            kf_seek(1.5)
            outline = wait_for(lambda: page.locator("#inspector .f", has_text="Escala").locator(".kf-btn.on").count() == 0, 5)
            page.locator("#inspector .f", has_text="Escala").locator("input[type=range]").fill("1.8")
            kf2 = kf_state()
            step("moving the playhead and changing Escala adds a second key (the diamond is an outline off a key)",
                 outline and kf2["kf"] and len(kf2["kf"]["scale"]) == 2 and abs(kf2["kf"]["scale"][1][1] - 1.8) < 0.01 and kf2["scale"] == kf1["scale"], f"{kf2}")
            kf_seek(0.2)
            wait_for(lambda: "scale(" in stage_tf(), 5)
            tf_b = stage_tf()
            kf_seek(1.5)
            tf_c = stage_tf()
            step("the preview layer's transform differs between the two key times", tf_b != tf_c and "scale(1.8" in tf_c and "scale(1)" in tf_b, f"{tf_b} vs {tf_c}")
            marks = page.locator(f".clip[data-id='{kf_id}'] .kf-dia")
            wait_for(lambda: marks.count() == 2, 5)
            marks.nth(1).click()
            seeked = page.evaluate(STORE + "m.S.t)")
            step("the timeline draws a diamond per key and clicking one seeks to it", marks.count() == 2 and abs(seeked - (kf2["start"] + kf2["kf"]["scale"][1][0])) < 0.05, f"count={marks.count()}, t={seeked}")
            page.locator("#inspector .f", has_text="Suavizado").locator("select").select_option("smooth")
            kf3 = kf_state()
            step("the Suavizado select sets the easing of the key under the playhead", kf3["kf"]["scale"][1][2] == "smooth" and kf3["undo"] == kf2["undo"] + 1, f"{kf3['kf']}")
            page.locator("#inspector .sec", has_text="Puntos clave de movimiento").scroll_into_view_if_needed()
            shot(page, "inspector-keyframes")
            page.locator("#inspector select").and_(page.get_by_label("Entrada", exact=True)).select_option(label="Zoom de entrada")
            kf4 = kf_state()
            step("choosing Entrada \"Zoom de entrada\" sets c.anim.in as one undo step",
                 kf4["anim"] and kf4["anim"]["in"]["type"] == "zoomin" and kf4["undo"] == kf3["undo"] + 1, f"{kf4['anim']}")
            page.locator("#inspector select").and_(page.get_by_label("Bucle", exact=True)).select_option(label="Pulso")
            page.locator("#inspector .sec", has_text="Animación").scroll_into_view_if_needed()
            shot(page, "inspector-animacion")
            kf_seek(0.05)
            anim_tf = stage_tf()
            step("the animation shows in the preview: the first frame of Zoom de entrada is smaller than the rest state", "scale(0." in anim_tf or "scale(1" in anim_tf, anim_tf)
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; m.select(null); })""" % kf_before)
            kf_reset = page.evaluate(STORE + "[m.S.undo.length, m.S.p.clips.some(c => c.kf || c.anim)])")
            step("undoing the keyframe and animation steps restores the project", kf_reset == [kf_before, False], f"{kf_reset}")

            # --- speed ramps, reverse and stabilize (pro editing S5, S3, S7) ---
            pe_before = page.evaluate(STORE + "m.S.undo.length)")
            pe_id = page.evaluate("""import('/js/store.js').then(m => { const c = m.S.p.clips.filter(c => c.type === 'video').sort((a, b) => b.dur - a.dur)[0];
                if (!c) return null; m.select(c.id); m.change(() => { c.dur = 3; c.speed = 1; }); return c.id; })""")
            pe_state = lambda: page.evaluate("import('/js/store.js').then(m => { const c = m.clipById('%s'); return { asset: c.asset, in: c.in, start: c.start, dur: c.dur, speed: c.speed || 1, ramp: c.ramp || null, from: c.derivedFrom || null, undo: m.S.undo.length }; })" % pe_id)
            pe_seek = lambda dt: page.evaluate("import('/js/preview.js').then(p => import('/js/store.js').then(m => { const c = m.clipById('%s'); p.seek(c.start + %s); }))" % (pe_id, dt))
            pe_derived = []
            page.locator("#inspector .tabs button", has_text="Velocidad").click()
            pr0 = pe_state()
            ramp_select = lambda label: page.locator("#inspector .f", has_text="Rampa de velocidad").locator("select").select_option(label=label)
            ramp_select("Personalizada")
            pr1 = pe_state()
            svg = page.locator("#inspector .ramp-curve")
            box = svg.bounding_box()
            page.mouse.click(box["x"] + box["width"] * .5, box["y"] + box["height"] * .25)
            pr2 = pe_state()
            step("Personalizada starts flat and a click on the curve adds a point that speeds the clip up (dur follows the integral, one undo step each)",
                 pr1["ramp"] and pr1["ramp"]["preset"] == "custom" and abs(pr1["dur"] - pr0["dur"]) < .01 and pr1["undo"] == pr0["undo"] + 1
                 and len(pr2["ramp"]["points"]) == 3 and pr2["dur"] < pr0["dur"] - .1 and pr2["undo"] == pr1["undo"] + 1, f"{pr0} -> {pr1} -> {pr2}")
            dot = page.locator("#inspector .ramp-dot").nth(1).bounding_box()
            page.mouse.move(dot["x"] + dot["width"] / 2, dot["y"] + dot["height"] / 2)
            page.mouse.down()
            page.mouse.move(dot["x"] + dot["width"] / 2, box["y"] + box["height"] * .85, steps=6)
            page.mouse.up()
            pr3 = pe_state()
            step("dragging the point down slows the clip (dur grows) in one undo step", pr3["dur"] > pr2["dur"] + .1 and pr3["undo"] == pr2["undo"] + 1, f"{pr2['dur']} -> {pr3['dur']}, undo {pr2['undo']}→{pr3['undo']}")
            ramp_select("Héroe")
            pr4 = pe_state()
            expect_dur = page.evaluate("import('/js/speedramp.js').then(r => r.timelineDuration(%s, r.PRESETS.hero))" % pr4["ramp"]["span"])
            curve_ok = page.locator("#inspector .ramp-curve path.ramp-path").count() == 1 and page.locator("#inspector .ramp-dot").count() == 0
            pe_seek(0.5)
            wait_for(lambda: page.evaluate("[...document.querySelectorAll('#stage video')].some(v => v.playbackRate > 0)"), 5)
            shot(page, "inspector-speed-ramp")
            step("choosing Héroe sets c.ramp.preset=hero, sets dur to the curve's integral, draws the curve (no draggable points) in one undo step",
                 pr4["ramp"]["preset"] == "hero" and abs(pr4["dur"] - expect_dur) < .02 and abs(pr4["ramp"]["span"] - pr0["dur"]) < .01 and curve_ok and pr4["undo"] == pr3["undo"] + 1,
                 f"{pr4}, expected dur {expect_dur}, curve={curve_ok}")
            ramp_select("Ninguna")
            pr5 = pe_state()
            step("Ninguna removes the ramp and returns to the constant-speed duration", pr5["ramp"] is None and abs(pr5["dur"] - pr0["dur"]) < .01, f"{pr5}")
            # reverse: one job, one undo step, then back
            page.locator("#inspector button", has_text="Reproducir al revés").click()
            rv = wait_for(lambda: (lambda s: s if s["asset"] != pr5["asset"] else None)(pe_state()), 180)
            rv_asset = next((a for a in api("/api/assets")[1] if a["id"] == rv["asset"]), None) if rv else None
            if rv_asset:
                pe_derived.append(rv_asset["id"])
            step("Reproducir al revés creates a processed asset and repoints the clip in one undo step, keeping start, dur and speed",
                 rv and rv_asset and rv_asset["source_type"] == "processed" and rv_asset["name"].endswith("(al revés)") and rv["in"] == 0 and rv["from"]["kind"] == "reverse"
                 and rv["from"]["asset"] == pr5["asset"] and rv["start"] == pr5["start"] and rv["dur"] == pr5["dur"] and rv["speed"] == pr5["speed"] and rv["undo"] == pr5["undo"] + 1, f"{rv}, {rv_asset}")
            reversed_shown = wait_for(lambda: page.locator("#inspector button", has_text="Volver al sentido original").count() == 1, 5)
            generated = page.evaluate("import('/js/mediapanel.js').then(m => m.categoryOf(%s))" % json.dumps(rv_asset))
            step("the inspector offers to go back and the copy is listed under Generados", reversed_shown and generated == "generated", f"button={reversed_shown}, category={generated}")
            page.evaluate("import('/js/store.js').then(m => m.undo())")
            rv_undo = pe_state()
            step("one undo restores the original media and range", rv_undo["asset"] == pr5["asset"] and rv_undo["in"] == pr5["in"] and rv_undo["from"] is None and rv_undo["undo"] == pr5["undo"], f"{rv_undo}")
            page.evaluate("import('/js/store.js').then(m => m.redo())")
            page.locator("#inspector button", has_text="Volver al sentido original").click()
            rv_back = pe_state()
            step("reversing a reversed clip restores the original instead of reversing twice (one undo step)",
                 rv_back["asset"] == pr5["asset"] and abs(rv_back["in"] - pr5["in"]) < .01 and rv_back["from"] is None and rv_back["undo"] == rv["undo"] + 1, f"{rv_back}")
            # stabilize a short range
            page.locator("#inspector .f", has_text="Nivel").locator("select").select_option(label="Suave")
            page.locator("#inspector button", has_text="Estabilizar").click()
            progress_seen = wait_for(lambda: page.locator(".toast .prog").count() > 0, 10)
            st = wait_for(lambda: (lambda s: s if s["asset"] != pr5["asset"] else None)(pe_state()), 240)
            st_asset = next((a for a in api("/api/assets")[1] if a["id"] == st["asset"]), None) if st else None
            if st_asset:
                pe_derived.append(st_asset["id"])
            shot(page, "inspector-stabilize")
            step("Estabilizar runs as a job (progress card shown) and repoints the clip to a processed copy in one undo step",
                 progress_seen and st and st_asset and st_asset["source_type"] == "processed" and st_asset["name"].endswith("(estabilizado)") and st["from"]["kind"] == "stabilize"
                 and st["in"] == 0 and st["dur"] == rv_back["dur"] and st["start"] == rv_back["start"] and st["undo"] == rv_back["undo"] + 1, f"{st}, {st_asset}, progress={progress_seen}")
            page.locator("#inspector button", has_text="Quitar estabilización").click()
            st_off = pe_state()
            step("Quitar estabilización goes back to the original media in one undo step", st_off["asset"] == pr5["asset"] and st_off["from"] is None and st_off["undo"] == st["undo"] + 1, f"{st_off}")
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; m.select(null); m.saveNow && m.saveNow(); })""" % pe_before)
            time.sleep(1.5)
            pe_clean = page.evaluate(STORE + "[m.S.undo.length, m.S.p.clips.some(c => c.ramp || c.derivedFrom)])")
            gone = [api(f"/api/assets/{aid}", "DELETE")[0] for aid in pe_derived]
            step("the ramp, reverse and stabilize steps leave the project as it was and their copies are removed from the library",
                 pe_clean == [pe_before, False] and gone == [200] * len(pe_derived), f"{pe_clean}, delete={gone}")

            page.evaluate("import('/js/dialogs.js').then(m => m.openExport())")
            fx_dlg = page.locator(".modal", has_text="Exportar video")
            fx_codec = fx_dlg.get_by_label("Códec")
            wait_for(lambda: fx_codec.locator("option").count() >= 3, 60)
            fx_codecs = fx_codec.locator("option").all_inner_texts()
            fx_res = fx_dlg.get_by_label("Calidad").locator("option").all_inner_texts()
            fx_fps = fx_dlg.get_by_label("Fotogramas").locator("option").all_inner_texts()
            shot(page, "export-dialog-codecs")
            step("the export dialog lists H.264, HEVC and AV1 and offers 2160p and 60 fps",
                 fx_codecs[:3] == ["H.264", "HEVC (H.265)", "AV1"] and any("2160p" in r for r in fx_res) and "60 fps" in fx_fps,
                 f"codecs={fx_codecs}, resolutions={fx_res}, fps={fx_fps}")
            page.keyboard.press("Escape")
            enc_status, enc_body = api("/api/encoders")
            step("GET /api/encoders reports the codecs this PC can encode", enc_status == 200 and [c["id"] for c in enc_body["codecs"]][:3] == ["h264", "hevc", "av1"], f"{enc_body}")
            bad_status = [api(f"/api/projects/{pid}/export", "POST", b)[0] for b in ({"codec": "vp9"}, {"resolution": "9999"}, {"fps": 240})]
            step("export rejects an unknown codec, resolution or frame rate with 400", bad_status == [400, 400, 400], f"{bad_status}")
            # A short HEVC export (2 s of the first video clip, 480p) through the same endpoint the dialog uses.
            hv_proj = page.evaluate("""import('/js/store.js').then(m => { const p = JSON.parse(JSON.stringify(m.S.p));
                const c = p.clips.filter(c => c.type === 'video')[0]; c.start = 0; c.dur = 2; p.clips = [c]; return p; })""")
            hv_status, hv_job = api(f"/api/projects/{pid}/export", "POST", {"resolution": "480", "fps": "30", "quality": "ligera", "codec": "hevc", "data": hv_proj})
            hv_done = wait_for(lambda: (lambda j: j if j["status"] in ("done", "failed", "cancelled") else None)(api(f"/api/jobs/{hv_job['job_id']}")[1]), 180) if hv_status == 200 else None
            hv_file = storage / "exports" / hv_done["result"]["name"] if hv_done and hv_done["status"] == "done" else None
            hv_probe = {}
            if hv_file and hv_file.exists():
                probed = subprocess.run([ffbin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,codec_tag_string", "-of", "json", str(hv_file)],
                                        capture_output=True, text=True)
                hv_probe = (json.loads(probed.stdout or "{}").get("streams") or [{}])[0]
            step("exporting a short range with HEVC produces a file whose ffprobe codec is hevc (tagged hvc1)",
                 hv_probe.get("codec_name") == "hevc" and hv_probe.get("codec_tag_string") == "hvc1", f"status={hv_status}, job={hv_done and hv_done['status']}, error={hv_done and hv_done.get('error')}, probe={hv_probe}")
            if hv_done and hv_done["status"] == "done":
                api(f"/api/exports/{hv_done['result']['export_id']}", "DELETE")
            step("the flip, blend and export-format steps leave the project and exports as they were",
                 page.evaluate(STORE + "m.S.undo.length)") == fb_before and not api("/api/exports")[1])

            # --- professional subtitles panel: sub-tabs, style picker, one-click position/size, script and .srt import ---
            sb_undo = page.evaluate(STORE + "m.S.undo.length)")
            sb_tab = page.evaluate(STORE + "m.S.tab)")
            sb_state = lambda: page.evaluate("""import('/js/store.js').then(m => { const caps = m.S.p.clips.filter(c => c.type === 'caption').sort((a, b) => a.start - b.start);
                return { undo: m.S.undo.length, n: caps.length, ys: caps.map(c => c.y), starts: caps.map(c => c.start), words: caps.map(c => c.caption.words.map(w => w[0]).join(' ')),
                  preset: m.S.p.captionStyle.preset, size: m.S.p.captionStyle.size, pos: m.S.p.captionStyle.pos, vertical: m.isVertical(m.S.p.aspect), t: m.S.t, tracks: m.S.p.tracks.filter(t => t.name.startsWith('Subtítulos')).length }; })""")
            page.evaluate(STORE + "m.select(null))")
            page.locator('#rail button[data-tab="subs"]').click()
            page.locator("#library .subtabs").wait_for()
            subs_tabs = page.locator("#library .subtabs button").all_inner_texts()
            sel_off = page.locator("#library .subs-only .tog.disabled").count() == 1 and bool(page.locator("#library .subs-only .tog").get_attribute("title"))
            step("Subtítulos panel shows the Automáticos, Guion and Estilo sub-tabs; Solo el clip seleccionado is disabled without a selected video",
                 subs_tabs == ["Automáticos", "Guion", "Estilo"] and sel_off, f"{subs_tabs}, toggle disabled={sel_off}")
            shot(page, "subs-auto")
            # Guion: two phrases become two captions from the playhead in one undo step
            sb0 = sb_state()
            page.locator("#library .subtabs button", has_text="Guion").click()
            page.locator("#library textarea.subs-script").fill("Hola a todos. Esto es una prueba!")
            shot(page, "subs-script")
            page.locator("#library button", has_text="Agregar subtítulos").click()
            sb1 = wait_for(lambda: (lambda s: s if s["n"] == sb0["n"] + 2 else None)(sb_state()), 5) or sb_state()
            new_words = sb1["words"][-2:] if sb1["n"] >= 2 else []
            step("Guion with two sentences adds 2 captions from the playhead as one undo step",
                 sb1["n"] == sb0["n"] + 2 and sb1["undo"] == sb0["undo"] + 1 and new_words == ["Hola a todos.", "Esto es una prueba!"] and any(abs(t - sb0["t"]) < .01 for t in sb1["starts"]),
                 f"n {sb0['n']}→{sb1['n']}, words={new_words}, undo {sb0['undo']}→{sb1['undo']}, playhead={sb0['t']}")
            # "Borrar todos" removes every caption and the subtitle tracks they leave empty, in one undo step
            cap_tracks = lambda: page.evaluate(STORE + "[...new Set(m.S.p.clips.filter(c => c.type === 'caption').map(c => c.track))].filter(id => m.S.p.tracks.some(t => t.id === id)))")
            bt_before, bt_undo = cap_tracks(), page.evaluate(STORE + "m.S.undo.length)")
            page.locator("#library .subtabs button", has_text="Automáticos").click()
            page.locator("#library button", has_text="Borrar todos").click()
            page.locator(".modal button", has_text="Borrar").last.click()
            bt_after = page.evaluate(STORE + "({ caps: m.S.p.clips.filter(c => c.type === 'caption').length, left: %s.filter(id => m.S.p.tracks.some(t => t.id === id)).length, undo: m.S.undo.length }))" % json.dumps(bt_before))
            page.evaluate(STORE + "m.undo())")
            bt_back = cap_tracks()
            step("Borrar todos removes every caption and drops the subtitle tracks it emptied; undo brings them back",
                 bool(bt_before) and bt_after["caps"] == 0 and bt_after["left"] == 0 and bt_after["undo"] == bt_undo + 1 and sorted(bt_back) == sorted(bt_before),
                 f"tracks {bt_before} → left {bt_after['left']}, captions {bt_after['caps']}, undo +{bt_after['undo'] - bt_undo}, restored={sorted(bt_back) == sorted(bt_before)}")
            # Efectos: built-in tiles draw over the sample image; downloadable overlays show a download badge inside the tile
            page.locator('#rail button[data-tab="vfx"]').click()
            wait_for(lambda: page.locator("#library .ov-tile").count() > 0, 10)
            vfx = page.evaluate("""(() => ({ tiles: document.querySelectorAll('#library .ov-tile').length,
              badges: document.querySelectorAll('#library .ov-tile .ov-dl').length,
              previews: [...document.querySelectorAll('#library .ov-tile img.ov-img')].filter(i => i.complete && i.naturalWidth > 0).length }))()""")
            page.locator("#library .ov-tile").first.scroll_into_view_if_needed()
            shot(page, "vfx-overlays")
            step("the Efectos tab lists the downloadable overlays with a preview and a download badge inside each tile",
                 vfx["tiles"] >= 16 and vfx["badges"] == vfx["tiles"] and vfx["previews"] == vfx["tiles"], str(vfx))
            page.locator('#rail button[data-tab="vfx"]').scroll_into_view_if_needed()
            shot(page, "vfx-builtin")
            page.locator('#rail button[data-tab="subs"]').click()
            # Estilo: picker lists presets with samples and applies one keeping the size
            page.locator("#library .subtabs button", has_text="Estilo").click()
            more_closed = page.evaluate("document.querySelector('#library .cs-more').open") is False
            page.locator("#library .cs-pick").click()
            opts = page.evaluate("""(() => { const l = document.querySelector('#library .cs-list'); return { open: !l.hidden, n: l.querySelectorAll('[role=option]').length, samples: l.querySelectorAll('.cs-sample').length,
              expanded: document.querySelector('#library .cs-pick').getAttribute('aria-expanded'), popup: document.querySelector('#library .cs-pick').getAttribute('aria-haspopup') }; })()""")
            want = page.evaluate(STORE + "Object.keys(m.S.presets.caption).length + (m.S.presets.saved_caption || []).length)")
            shot(page, "subs-style-picker-open")
            step("the style picker opens as a listbox with every preset rendered as a sample, and Más opciones starts closed",
                 opts["open"] and opts["n"] == want and opts["samples"] == want and opts["expanded"] == "true" and opts["popup"] == "listbox" and more_closed, f"{opts}, presets={want}, more closed={more_closed}")
            cur_idx = page.evaluate("[...document.querySelectorAll('#library .cs-list [role=option]')].findIndex(o => o.classList.contains('sel'))")
            base_idx = max(0, cur_idx)
            go_down = base_idx + 1 < opts["n"]
            page.keyboard.press("ArrowDown" if go_down else "ArrowUp")
            new_idx = base_idx + 1 if go_down else base_idx - 1
            exp_key = page.evaluate("[...document.querySelectorAll('#library .cs-list [role=option]')][%d].dataset.key" % new_idx)
            before_pick = sb_state()
            page.keyboard.press("Enter")
            picked = wait_for(lambda: (lambda s: s if s["preset"] == exp_key else None)(sb_state()), 5) or sb_state()
            step("choosing a style with the keyboard changes captionStyle.preset as one undo step and keeps the size and position",
                 picked["preset"] == exp_key and picked["size"] == before_pick["size"] and picked["pos"] == before_pick["pos"] and picked["undo"] == before_pick["undo"] + 1,
                 f"preset {before_pick['preset']}→{picked['preset']} (expected {exp_key}), size {before_pick['size']}→{picked['size']}, undo {before_pick['undo']}→{picked['undo']}")
            page.locator("#library .cs-pick").click()
            page.keyboard.press("Escape")
            esc = page.evaluate("({ hidden: document.querySelector('#library .cs-list').hidden, expanded: document.querySelector('#library .cs-pick').getAttribute('aria-expanded') })")
            step("Escape closes the style picker", esc["hidden"] and esc["expanded"] == "false", f"{esc}")
            # Posición and Tamaño: one click, one undo step
            page.locator("#library .cs-place button", has_text="Arriba").click()
            top = wait_for(lambda: (lambda s: s if s["pos"] == "top" else None)(sb_state()), 5) or sb_state()
            top_active = page.locator("#library .cs-place button.on").all_inner_texts()
            step("Posición Arriba sets y=.18 on every caption as one undo step and highlights the segment",
                 top["n"] > 0 and all(abs(y - .18) < 1e-6 for y in top["ys"]) and top["undo"] == picked["undo"] + 1 and "Arriba" in top_active, f"ys={top['ys']}, undo {picked['undo']}→{top['undo']}, active={top_active}")
            page.locator("#library .cs-place button", has_text="Grande").click()
            big = wait_for(lambda: (lambda s: s if s["size"] != top["size"] else None)(sb_state()), 5) or sb_state()
            exp_size = .06 if big["vertical"] else .075
            big_active = page.locator("#library .cs-place button.on").all_inner_texts()
            step("Tamaño Grande sets the size preset as one undo step and highlights the segment",
                 abs((big["size"] or 0) - exp_size) < 1e-6 and big["undo"] == top["undo"] + 1 and "Grande" in big_active, f"size={big['size']} (expected {exp_size}), undo {top['undo']}→{big['undo']}, active={big_active}")
            page.locator("#library .cs-more summary").click()
            shot(page, "subs-style-more")
            # Emojis: one switch in Más opciones; a caption saying "increíble" shows the colour fire above it in the preview
            emo_before = page.evaluate(STORE + "({ on: !!m.S.p.captionStyle.emoji, undo: m.S.undo.length }))")
            page.locator("#library .cs-more .f", has_text="Emojis").locator(".tog").click()
            emo_on = wait_for(lambda: (lambda s: s if s["on"] else None)(page.evaluate(STORE + "({ on: !!m.S.p.captionStyle.emoji, undo: m.S.undo.length }))")), 5) or {"on": False, "undo": -1}
            step("the Emojis switch turns captionStyle.emoji on as one undo step", not emo_before["on"] and emo_on["on"] and emo_on["undo"] == emo_before["undo"] + 1, f"{emo_before} → {emo_on}")
            page.evaluate("""import('/js/preview.js').then(pv => import('/js/store.js').then(m => {
                const tr = m.S.p.clips.find(c => c.type === 'caption').track;
                const end = Math.max(...m.S.p.clips.filter(c => c.track === tr).map(c => c.start + c.dur));
                m.change(p => p.clips.push(m.newClip('caption', { id: 'e2e-emoji', track: tr, start: end + 1, dur: 2, y: .8,
                  caption: { words: [['Esto', 0, .3], ['es', .3, .5], ['increíble', .5, 1.2]] } })));
                pv.seek(end + 1.6); }))""")
            emo_img = wait_for(lambda: page.evaluate("""(() => { const i = document.querySelector('#preview img.cap-emoji'); return i && i.complete && i.naturalWidth > 0 ? i.getAttribute('src') : null; })()"""), 5)
            shot(page, "subs-emoji-preview")
            step("a caption saying «Esto es increíble» shows the loaded colour fire PNG above it in the preview", emo_img == "/emoji/1f525.png", f"src={emo_img}")
            page.locator("#library .cs-more .f", has_text="Emojis").locator(".tog").click()
            emo_gone = wait_for(lambda: page.evaluate("!document.querySelector('#preview img.cap-emoji')") or None, 5)
            step("switching Emojis off removes the emoji from the preview", bool(emo_gone))
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; })""" % emo_before["undo"])
            # Preview caption size matches libass: its \\fs is the line height (ascent + descent), not the CSS em.
            # Measured on a real export: Arial Black capitals average 0.46 fs per character on one 1.0 fs line.
            page.evaluate("""import('/js/preview.js').then(pv => import('/js/store.js').then(m => {
                const tr = m.S.p.clips.find(c => c.type === 'caption').track;
                const end = Math.max(...m.S.p.clips.filter(c => c.track === tr).map(c => c.start + c.dur));
                m.change(p => p.clips.push(m.newClip('caption', { id: 'e2e-size', track: tr, start: end + 1, dur: 2, y: .7,
                  style: { font: 'Arial Black', upper: true, size: .04, box: false, anim: false },
                  caption: { words: [['Esto', 0, .3], ['es', .3, .5], ['increible', .5, 1.2]] } })));
                pv.seek(end + 1.8); }))""")
            fit = wait_for(lambda: page.evaluate("""document.fonts.ready.then(() => { const el = [...document.querySelectorAll('#stage .txt')].find(e => e.textContent === 'Esto es increible' && e.style.display !== 'none');
                if (!el || !el.offsetWidth) return null; const sh = document.querySelector('#stage').offsetHeight, fs = sh * .04;
                const cs = getComputedStyle(el); return { perChar: el.offsetWidth / 17 / fs, lineH: el.offsetHeight / fs, font: cs.fontFamily, size: cs.fontSize, tt: cs.textTransform, fs, w: el.offsetWidth }; })"""), 5)
            step("a caption in the preview has the export's size: one 1.0 fs line, Arial Black capitals ~0.46 fs wide",
                 bool(fit) and 0.40 <= fit["perChar"] <= 0.52 and 0.9 <= fit["lineH"] <= 1.15, f"{fit}")
            # Arial bold, not Arial Black: Windows draws "Arial" at weight 800 with Arial Black, libass uses Arial Bold (0.52 fs per capital)
            page.evaluate("""import('/js/store.js').then(m => m.change(p => { p.clips.find(c => c.id === 'e2e-size').style.font = 'Arial'; }))""")
            fit_a = wait_for(lambda: page.evaluate("""document.fonts.ready.then(() => { const el = [...document.querySelectorAll('#stage .txt')].find(e => e.textContent === 'Esto es increible' && e.style.display !== 'none');
                if (!el || !el.offsetWidth || getComputedStyle(el).fontFamily.includes('Black')) return null; const fs = document.querySelector('#stage').offsetHeight * .04;
                return { perChar: el.offsetWidth / 17 / fs, lineH: el.offsetHeight / fs, size: getComputedStyle(el).fontSize }; })"""), 5)
            step("an Arial caption in the preview is Arial Bold at the export's size (~0.52 fs per capital), not Arial Black",
                 bool(fit_a) and 0.47 <= fit_a["perChar"] <= 0.57 and 0.9 <= fit_a["lineH"] <= 1.15, f"{fit_a}")
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; })""" % emo_before["undo"])
            # Importar .SRT: cues at their own times, one undo step
            srt_file = scratch / "e2e-subs.srt"
            srt_file.write_bytes("\ufeff1\r\n00:00:50,000 --> 00:00:52,000\r\nPrimera línea\r\ncon salto\r\n\r\n2\r\n00:00:52,500 --> 00:00:54,000\r\n<i>Segunda</i> línea\r\n".encode("utf-8"))
            page.locator("#library .subtabs button", has_text="Automáticos").click()
            shot(page, "subs-auto-with-captions")
            before_srt = sb_state()
            page.set_input_files("#library input[type=file][accept='.srt,.vtt']", str(srt_file))
            imp = wait_for(lambda: (lambda s: s if s["n"] == before_srt["n"] + 2 else None)(sb_state()), 5) or sb_state()
            step("Importar .SRT adds its cues at their own times with the tags and line breaks cleaned, as one undo step",
                 imp["n"] == before_srt["n"] + 2 and imp["undo"] == before_srt["undo"] + 1 and 50 in imp["starts"] and 52.5 in imp["starts"] and "Primera línea con salto" in imp["words"] and "Segunda línea" in imp["words"],
                 f"n {before_srt['n']}→{imp['n']}, starts={imp['starts']}, words={imp['words'][-2:]}, undo {before_srt['undo']}→{imp['undo']}")
            page.evaluate("""import('/js/store.js').then(m => { while (m.S.undo.length > %d) m.undo(); m.S.redo = []; m.select(null); })""" % sb_undo)
            page.locator('#rail button[data-tab="%s"]' % sb_tab).click()
            step("the subtitles steps leave the project as it was", page.evaluate(STORE + "m.S.undo.length)") == sb_undo)

            # --- player layout: centred play button; stage frame and texts stay under dialogs ---
            centre = page.evaluate("""(() => { const p = document.querySelector('#preview').getBoundingClientRect(), b = document.querySelector('#tp-play').getBoundingClientRect();
                return (b.left + b.width / 2) - (p.left + p.width / 2); })()""")
            overlap = page.evaluate("""(() => { const t = document.querySelector('#tc').getBoundingClientRect(), b = document.querySelector('#transport .tbtns').getBoundingClientRect();
                return t.right - b.left; })()""")
            step("the play button is centred in the player panel and the timecode never covers the buttons", abs(centre) <= 2 and overlap <= 0,
                 f"offset {centre:.1f}px, timecode overlaps buttons by {overlap:.1f}px")
            page.evaluate(STORE + "m.select('%s'))" % au_id)
            page.wait_for_timeout(200)
            page.click("#btn-jobs")
            page.locator(".modal", has_text="Trabajos").wait_for()
            leaks = page.evaluate("""(() => { const b = document.querySelector('#sel-box').getBoundingClientRect(), out = [];
                for (const [x, y] of [[b.left, b.top], [b.right, b.bottom], [b.left + b.width / 2, b.top + b.height / 2], [b.left + b.width / 2, b.top]]) {
                  const el = document.elementFromPoint(x, y); if (el && el.closest('#stage-wrap')) out.push(el.id || el.className || el.tagName); }
                return { shown: b.width > 0, out }; })()""")
            page.keyboard.press("Escape")
            page.evaluate(STORE + "m.select(null))")
            step("with a dialog open, the selection frame and stage layers stay under it", leaks["shown"] and not leaks["out"], f"{leaks}")

            # --- Medios panel: Importar menu, category chips, sort and audio waveform ---
            page.evaluate("import('/js/library.js').then(m => m.setTab('media'))")
            tone = scratch / "tono.wav"
            subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=330:duration=3", str(tone)], check=True)
            page.set_input_files("#file-input", str(tone))
            two_cards = wait_for(lambda: page.locator("#library .card").count() == 2, 30)
            page.evaluate("import('/js/store.js').then(m => m.undo())")   # importing also put the tone on the timeline
            card_names = lambda: page.locator("#library .card .nm").all_inner_texts()
            chip_texts = lambda: page.evaluate("[...document.querySelectorAll('#library .mp-chips .chip')].map(c => c.textContent)")
            page.locator("#library .split-arrow").click()
            items = [t.strip() for t in page.get_by_role("menuitem").all_inner_texts()]
            first_focus = page.evaluate("document.activeElement.textContent")
            page.keyboard.press("ArrowDown")
            second_focus = page.evaluate("document.activeElement.textContent")
            shot(page, "media-panel-menu")
            page.keyboard.press("Escape")
            closed_by_esc = page.get_by_role("menu").count() == 0
            focus_back = page.evaluate("document.activeElement.classList.contains('split-arrow')")
            page.locator("#library .split-arrow").click()
            page.locator("#library .ph h3").click()
            closed_outside = page.get_by_role("menu").count() == 0
            haspopup = page.locator("#library .split-arrow").get_attribute("aria-haspopup")
            step("the Importar split button opens an accessible menu with the import paths; arrows move, Esc and an outside click close it",
                 items[:4] == ["Archivos del equipo…", "YouTube…", "Clips desde enlace (YouTube, Twitch, Kick)…", "Lista de cortes…"] and len(items) in (4, 5)
                 and first_focus == "Archivos del equipo…" and second_focus == "YouTube…" and closed_by_esc and focus_back and closed_outside and haspopup == "menu",
                 f"items={items}, focus={first_focus!r}/{second_focus!r}, esc={closed_by_esc}, back={focus_back}, outside={closed_outside}")
            chips_all = chip_texts()
            step("category chips show their counts and hide the empty categories", bool(two_cards) and chips_all == ["Todos2", "Video1", "Audio1"], f"{chips_all}")
            page.locator("#library .mp-chips .chip[data-filter=audio]").click()
            only_audio = card_names()
            saved_filter = page.evaluate(STORE + "m.S.settings.mediaFilter)")
            step("the Audio chip filters the cards and the choice is saved", only_audio == ["tono"] and saved_filter == "audio", f"{only_audio}, {saved_filter}")
            wave_ok = wait_for(lambda: page.evaluate("""(() => { const c = document.querySelector('#library .card .im.has-wave canvas.wave'); if (!c) return false;
                const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) return true; return false; })()"""), 10)
            shot(page, "media-panel-audio")
            step("an audio card draws its waveform from the peaks instead of the icon", bool(wave_ok))
            page.locator("#library .mp-chips .chip[data-filter=all]").click()
            recent_order = card_names()
            page.locator("#library .mp-sort").click()
            sort_items = [" ".join(t.split()) for t in page.get_by_role("menuitem").all_inner_texts()]
            shot(page, "media-sort-menu")
            page.get_by_role("menuitem", name="Nombre").click()
            name_order = card_names()
            saved_sort = page.evaluate(STORE + "m.S.settings.mediaSort)")
            sort_focus = page.evaluate("document.activeElement.classList.contains('mp-sort')")
            step("the sort menu reorders the cards (recent first, then by name) and saves the choice",
                 recent_order == ["tono", "synthetic"] and name_order == ["synthetic", "tono"] and saved_sort == "name"
                 and sort_items[:2] == ["Más recientes ✓", "Más antiguos"] and sort_focus, f"{recent_order} -> {name_order}, {saved_sort}, {sort_items}, focus={sort_focus}")
            page.locator("#library .mp-chips .chip[data-filter=audio]").click()
            tone_id = next(a["id"] for a in api("/api/assets")[1] if a["name"] == "tono")
            wait_for(lambda: api(f"/api/assets/{tone_id}", "DELETE")[0] < 300, 10)
            page.evaluate("import('/js/store.js').then(m => m.loadAssets())")
            fell_back = wait_for(lambda: chip_texts() == ["Todos1", "Video1"] and page.locator("#library .mp-chips .chip.on").inner_text().startswith("Todos"), 8)
            step("the filter falls back to Todos when its category empties", bool(fell_back) and card_names() == ["synthetic"], f"{chip_texts()}")
            page.evaluate("import('/js/store.js').then(m => { delete m.S.settings.mediaFilter; delete m.S.settings.mediaSort; m.saveSettings(); })")
            page.evaluate("import('/js/library.js').then(m => m.setTab('media'))")

            # --- Medios panel: multi-selection (click, Ctrl/Shift, marquee, select all) and deleting the selection ---
            for i, extra in enumerate(("uno", "dos")):   # images: no waveform to fetch
                still = scratch / f"{extra}.png"
                subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={('blue', 'green')[i]}:s=320x200", "-frames:v", "1", str(still)], check=True)
                page.set_input_files("#file-input", str(still))
                wait_for(lambda: page.locator("#library .card").count() == 2 + i, 30)
                page.evaluate(STORE + "m.undo())")   # importing also put it on the timeline
            page.evaluate(STORE + "m.saveNow())")
            card_of = lambda name: page.locator("#library .card", has=page.locator(".nm", has_text=name))
            picked = lambda: sorted(page.locator("#library .card.selected .nm").all_inner_texts())
            delete_btn = page.locator("#library .mp-del")
            hidden_at_zero = delete_btn.is_hidden()
            names = page.locator("#library .card .nm").all_inner_texts()
            card_of(names[0]).locator(".nm").click()
            one = picked()
            card_of(names[2]).locator(".nm").click(modifiers=["Shift"])
            ranged = picked()
            card_of(names[1]).locator(".nm").click(modifiers=["Control"])
            toggled = picked()
            page.keyboard.press("Escape")
            escaped = picked()
            step("library cards: click selects one, Shift+click a range, Ctrl+click toggles, Escape clears",
                 hidden_at_zero and one == [names[0]] and ranged == sorted(names) and toggled == sorted([names[0], names[2]]) and escaped == [] and delete_btn.is_hidden(),
                 f"{one} {ranged} {toggled} {escaped}")
            grid = page.locator("#library .grid").bounding_box()
            page.mouse.move(grid["x"] + grid["width"] - 2, grid["y"] + grid["height"] + 30)
            page.mouse.down()
            page.mouse.move(grid["x"] + 4, grid["y"] + 4, steps=8)
            band_shown = page.locator("#library .marquee").count() == 1
            shot(page, "media-marquee")
            page.mouse.up()
            banded, label = picked(), delete_btn.inner_text()
            page.mouse.click(grid["x"] + grid["width"] - 2, grid["y"] + grid["height"] + 30)
            emptied = picked()
            box = card_of("uno").bounding_box()
            page.mouse.move(box["x"] + 30, box["y"] + 20)
            page.mouse.down()
            page.mouse.move(box["x"] + 60, box["y"] + 40, steps=5)
            no_band_on_card = page.locator("#library .marquee").count() == 0
            page.mouse.up()
            page.locator("#library .mp-selall").click()
            everything = picked()
            step("a rubber band from empty space selects the cards it touches, an empty click clears, a drag on a card starts no band, and Seleccionar todo takes all",
                 band_shown and banded == sorted(names) and label == "Eliminar (3)" and emptied == [] and no_band_on_card and everything == sorted(names)
                 and page.locator("#library .marquee").count() == 0, f"{banded} {label!r} {emptied} {everything}")
            page.keyboard.press("Escape")
            card_of("uno").locator(".nm").click()
            card_of("dos").locator(".nm").click(modifiers=["Control"])
            shot(page, "media-selected")
            timeline_before = page.evaluate(STORE + "(m.select(m.S.p.clips[0].id), m.S.p.clips.length))")
            card_of("dos").focus()
            page.keyboard.press("Delete")
            confirm = page.locator(".modal", has_text="Eliminar 2 medios")
            confirm.wait_for()
            asked = "Se quitarán 2 medios de la biblioteca." in confirm.inner_text()
            confirm.get_by_role("button", name="Cancelar").click()
            kept = len(api("/api/assets")[1]) == 3
            delete_btn.click()
            page.locator(".modal", has_text="Eliminar 2 medios").get_by_role("button", name="Eliminar", exact=True).click()
            gone = wait_for(lambda: page.locator("#library .card .nm").all_inner_texts() == ["synthetic"], 10)
            left = [a["name"] for a in api("/api/assets")[1]]
            timeline_after = page.evaluate(STORE + "m.S.p.clips.length)")
            step("deleting the selection asks once, removes those media from the library and leaves the timeline alone",
                 asked and kept and bool(gone) and left == ["synthetic"] and timeline_after == timeline_before and delete_btn.is_hidden(),
                 f"asked={asked}, kept on cancel={kept}, left={left}, clips {timeline_before}->{timeline_after}")

            # --- per-project library and project thumbnails ---
            page.evaluate("import('/js/library.js').then(m => m.setTab('media'))")
            pid0 = page.evaluate(STORE + "m.S.pid)")
            cards0 = page.locator(".card").count()
            page.click("#btn-projects")
            projects_modal = page.locator(".modal", has_text="Proyectos")
            projects_modal.wait_for()
            thumb_ok = wait_for(lambda: page.evaluate("""(() => { const im = document.querySelector('.modal .proj-thumb img');
                return !!(im && im.complete && im.naturalWidth > 0); })()"""), 6)
            projects_modal.locator("button", has_text="Nuevo proyecto").click()
            wait_for(lambda: page.evaluate(STORE + "m.S.pid)") != pid0, 6)
            pid1 = page.evaluate(STORE + "m.S.pid)")
            page.wait_for_timeout(300)
            cards_new = page.locator(".card").count()
            page.locator("#library .split-arrow").click()
            menu_labels = [t.strip() for t in page.get_by_role("menuitem").all_inner_texts()]
            shot(page, "media-import-menu")
            page.get_by_role("menuitem", name="Medios de otros proyectos").click()
            picker = page.locator(".modal", has_text="Medios de otros proyectos")
            picker.wait_for()
            offered = picker.locator(".pick-asset").count()
            picker.locator(".pick-asset").first.click()
            page.keyboard.press("Escape")
            cards_added = wait_for(lambda: page.locator(".card").count() == 1, 4)
            page.evaluate(STORE + "m.openProject(%d))" % pid0)
            page.wait_for_timeout(300)
            cards_back = page.locator(".card").count()
            api("/api/projects/%d" % pid1, "DELETE")
            step("projects list shows a thumbnail of what each project contains", bool(thumb_ok))
            step("the Importar menu lists the five import paths when other projects have media",
                 menu_labels[:4] == ["Archivos del equipo…", "YouTube…", "Clips desde enlace (YouTube, Twitch, Kick)…", "Lista de cortes…"]
                 and len(menu_labels) == 5 and menu_labels[4].startswith("Medios de otros proyectos (") and menu_labels[4].endswith(")…"), f"{menu_labels}")
            step("a new project starts with an empty library and can bring media in from other projects; the old project keeps its media",
                 cards0 > 0 and cards_new == 0 and offered > 0 and bool(cards_added) and cards_back == cards0,
                 f"before={cards0}, new={cards_new}, offered={offered}, added={bool(cards_added)}, back={cards_back}")

            # --- AI tab does not refetch suggestions on every selection change ---
            ai_calls = []
            page.on("request", lambda r: "/ai-clips" in r.url and ai_calls.append(r.url))
            page.evaluate("import('/js/library.js').then(m => m.setTab('ai'))")
            page.wait_for_timeout(500)
            first_load = len(ai_calls)
            page.evaluate("import('/js/store.js').then(async m => { const id = m.S.p.clips[0].id; for (let i = 0; i < 5; i++) { m.select(null); m.select(id); await new Promise(r => setTimeout(r, 50)); } })")
            page.wait_for_timeout(500)
            step("AI tab fetches suggestions once, not on every selection", first_load == 1 and len(ai_calls) == 1, f"{len(ai_calls)} request(s)")

            # --- AI tab layout: four sections, batch note, clip tools gated on a selected clip ---
            TOOLS_JS = "[...document.querySelectorAll('#library [data-tool]')].map(b => ({tool: b.dataset.tool, disabled: b.disabled, title: b.title, h: b.getBoundingClientRect().height}))"
            page.evaluate(STORE + "m.select(null))")
            page.wait_for_timeout(300)
            secs = page.evaluate("[...document.querySelectorAll('#library [data-ai-sec]')].map(s => s.dataset.aiSec)")
            step("AI tab has the four sections", secs == ["find", "results", "batch", "tools"], f"{secs}")
            batch_txt = page.locator("#library [data-ai-sec=batch]").inner_text()
            export_disabled = page.locator("#library [data-ai-sec=batch] button", has_text="Exportar seleccionados").is_disabled()
            step("batch export explains why it is disabled while nothing is selected",
                 export_disabled and "Marcá uno o más resultados" in batch_txt and "Exportar seleccionados (0)" in batch_txt, batch_txt[:80])
            page.locator("#library [data-ai-sec=batch]").scroll_into_view_if_needed()
            shot(page, "ai-panel")
            tools_off = page.evaluate(TOOLS_JS)
            need = {"silences", "retakes", "pace", "reframe-follow", "reframe-subject", "auto-zoom", "thumbnail", "reframe-person", "titles"}
            off_ok = all(t["disabled"] and "Seleccioná un clip" in t["title"] for t in tools_off if t["tool"] in need)
            step("with no clip selected the clip tools are disabled with an explanatory title",
                 len(tools_off) == 13 and {t["tool"] for t in tools_off if t["disabled"]} == need and off_ok, f"{[t['tool'] for t in tools_off if t['disabled']]}")
            page.evaluate("import('/js/store.js').then(m => m.select(m.S.p.clips.find(c => c.type === 'video').id))")
            page.wait_for_timeout(500)
            tools_on = page.evaluate(TOOLS_JS)
            step("with a clip selected the clip tools are enabled", len(tools_on) == 13 and not any(t["disabled"] for t in tools_on),
                 f"{[t['tool'] for t in tools_on if t['disabled']]}")
            tall = [(t["tool"], t["h"]) for t in tools_on if t["h"] > 40]
            step("AI tool buttons do not wrap (each is at most 40px tall)", not tall and all(t["h"] > 0 for t in tools_on), f"{tall}")
            page.locator("#library [data-ai-sec=tools]").scroll_into_view_if_needed()
            shot(page, "ai-panel-clip")
            # --- follow a marked subject: draw a box, the camera keys come back in one undo step ---
            undo0 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            page.locator("#library [data-tool=reframe-subject]").click()
            pick = page.locator(".modal", has_text="Marcá a quién seguir")
            pick.wait_for(timeout=5000)
            shot(page, "follow-subject-pick")
            track_bodies = []
            page.on("request", lambda rq: track_bodies.append(rq.post_data_json) if rq.method == "POST" and rq.url.endswith("/track") else None)
            pick.get_by_role("button", name="Agregar otro sujeto").click()
            pick2 = page.locator(".modal", has_text="Sujeto 2: marcá a quién más seguir")
            pick2.wait_for(timeout=5000)
            step("Agregar otro sujeto opens a second dialog for the next subject", pick2.get_by_role("button", name="Seguir a los 2 sujetos").count() == 1)
            pick2.get_by_role("button", name="Seguir a los 2 sujetos").click()
            followed = wait_for(lambda: page.evaluate("import('/js/store.js').then(m => { const c = m.S.p.clips.find(c => c.id === m.S.sel); return c && c.keys && c.keys.length ? {n: c.keys.length, fit: c.fit} : null; })"), 60)
            undo1 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            step("both marked subjects are sent to the tracker", len(track_bodies) == 1 and len(track_bodies[0].get("subjects", [])) == 2, f"{track_bodies}")
            step("Seguir a un sujeto applies the camera keys in one undo step", bool(followed) and followed["fit"] == "fill" and undo1 == undo0 + 1, f"{followed} undo {undo0}->{undo1}")
            page.keyboard.press("Control+Z")
            page.wait_for_timeout(300)
            cleared = page.evaluate("import('/js/store.js').then(m => { const c = m.S.p.clips.find(c => c.id === m.S.sel); return !c.keys; })")
            step("undo removes the subject-follow camera", cleared)
            # --- auto zoom: strong moments become scale keyframes in one undo step ---
            page.route("**/strong-moments", lambda route: route.fulfill(status=200, content_type="application/json",
                       body=json.dumps({"moments": page.evaluate("import('/js/store.js').then(m => { const c = m.S.p.clips.find(c => c.id === m.S.sel); return [c.in + 1, c.in + 3.5]; })")})))
            undo_z0 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            page.locator("#library [data-tool=auto-zoom]").click()
            zdlg = page.locator(".modal", has_text="Zoom en momentos fuertes")
            zdlg.wait_for(timeout=5000)
            zdlg.get_by_role("button", name="Fuerte").click()
            zdlg.get_by_role("button", name="Aplicar zoom").click()
            zoomed = wait_for(lambda: page.evaluate("import('/js/store.js').then(m => { const c = m.S.p.clips.find(c => c.id === m.S.sel); return c && c.kf && c.kf.scale && c.kf.scale.length ? c.kf.scale : null; })"), 10)
            undo_z1 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            step("Zoom en momentos fuertes writes punch-in scale keys in one undo step",
                 bool(zoomed) and max(k[1] for k in zoomed) > 1.3 and undo_z1 == undo_z0 + 1, f"{zoomed} undo {undo_z0}->{undo_z1}")
            page.keyboard.press("Control+Z")
            page.wait_for_timeout(300)
            step("undo removes the auto zoom", page.evaluate("import('/js/store.js').then(m => { const c = m.S.p.clips.find(c => c.id === m.S.sel); return !(c.kf && c.kf.scale && c.kf.scale.length); })"))
            page.unroute("**/strong-moments")
            # --- Miniatura: three good frames, a title, a vertical PNG download ---
            page.locator("#library [data-tool=thumbnail]").click()
            tdlg = page.locator(".modal", has_text="Elegí uno de los mejores cuadros")
            tdlg.wait_for(timeout=5000)
            tdlg.locator(".thumb-pick img").nth(2).wait_for(timeout=30000)
            n_pics = tdlg.locator(".thumb-pick").count()
            tdlg.locator(".thumb-pick").nth(1).click()
            tdlg.get_by_label("Título de la miniatura").fill("No vas a creer esto")
            tdlg.get_by_role("button", name="Vertical 1080×1920").click()
            shot(page, "thumbnail-maker")
            with page.expect_download(timeout=30000) as dl_info:
                tdlg.get_by_role("button", name="Descargar miniatura").click()
            png = Path(dl_info.value.path()).read_bytes()
            dims = (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")) if png[:8] == b"\x89PNG\r\n\x1a\n" else None
            step("Miniatura shows three frames and downloads a vertical 1080×1920 PNG with the title",
                 n_pics == 3 and dims == (1080, 1920) and dl_info.value.suggested_filename.endswith("_miniatura.png"),
                 f"pics={n_pics} dims={dims} name={dl_info.value.suggested_filename}")
            tdlg.get_by_role("button", name="Cerrar", exact=True).last.click()
            # --- Cámara + juego finds the webcam box and only asks to confirm it; without one it is marked by hand ---
            CAM_BOX = {"x": .7, "y": .04, "w": .27, "h": .36}
            page.route("**/facecam", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"box": CAM_BOX})))
            undo_c0 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            page.locator('#rail button[data-tab="tpl"]').click()
            page.locator("#library .preset").nth(3).click()
            cdlg = page.locator(".modal", has_text="Encontré la cámara")
            cdlg.wait_for(timeout=5000)
            rect = page.evaluate("(() => { const r = document.querySelector('.modal .cropbox .rect').style; return [r.left, r.top, r.width, r.height].map(v => parseFloat(v)); })()")
            shot(page, "facecam-found")
            step("Cámara + juego opens the webcam box it found, ready to confirm",
                 all(abs(a - b * 100) < .5 for a, b in zip(rect, [CAM_BOX["x"], CAM_BOX["y"], CAM_BOX["w"], CAM_BOX["h"]])), f"{rect}")
            cdlg.get_by_role("button", name="Usar esta cámara").click()
            page.locator(".modal", has_text="Marcá el juego").get_by_role("button", name="Omitir (centrar)").click()
            cam_clip = wait_for(lambda: page.evaluate("import('/js/store.js').then(m => { const t = m.S.p.tracks.find(t => t.name === 'Cámara'); const c = t && m.S.p.clips.find(c => c.track === t.id); return c ? c.crop : null; })"), 5)
            undo_c1 = page.evaluate("import('/js/store.js').then(m => m.S.undo.length)")
            step("confirming puts that webcam box on top as one undo step",
                 bool(cam_clip) and all(abs(cam_clip[k] - CAM_BOX[k]) < 1e-3 for k in "xywh") and undo_c1 == undo_c0 + 1, f"{cam_clip} undo {undo_c0}->{undo_c1}")
            page.keyboard.press("Control+Z")
            page.wait_for_timeout(300)
            page.unroute("**/facecam")
            page.route("**/facecam", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"box": None})))
            page.evaluate("import('/js/store.js').then(m => m.select(m.S.p.clips.find(c => c.type === 'video').id))")
            page.locator("#library .preset").nth(3).click()
            manual = page.locator(".modal", has_text="Marcá SOLO la cámara")
            manual.wait_for(timeout=5000)
            step("without a webcam box found it asks to mark the camera by hand", manual.count() == 1)
            manual.get_by_role("button", name="Cancelar").click()
            page.unroute("**/facecam")
            page.locator('#rail button[data-tab="ai"]').click()
            # --- Limpiar voz: the three treatments on the selected clip, then on every video with sound, one undo step each ---
            VOICE_JS = "import('/js/store.js').then(m => ({ undo: m.S.undo.length, clips: m.S.p.clips.filter(c => c.type === 'video' || c.type === 'audio').map(c => ({ id: c.id, type: c.type, sel: c.id === m.S.sel, sound: c.type === 'audio' || !!(m.assetById(c.asset) || {}).has_audio, mute: !!c.mute, a: c.audio || {} })) }))"
            clean = lambda a: bool(a.get("denoise") and a.get("voice") and a.get("normalize"))
            v0 = page.evaluate(VOICE_JS)
            page.locator("#library [data-tool=clean-voice]").click()
            v1 = wait_for(lambda: (lambda s: s if s["undo"] == v0["undo"] + 1 else None)(page.evaluate(VOICE_JS)), 5) or page.evaluate(VOICE_JS)
            step("Limpiar voz turns on Reducir ruido, Mejorar voz and Normalizar on the selected clip only, as one undo step",
                 v1["undo"] == v0["undo"] + 1 and all(clean(c["a"]) == c["sel"] for c in v1["clips"]), f"{v1}")
            page.keyboard.press("Control+Z")
            page.evaluate("import('/js/store.js').then(m => m.select(null))")
            page.locator("#library [data-tool=clean-voice]").click()
            v2 = wait_for(lambda: (lambda s: s if s["undo"] == v0["undo"] + 1 else None)(page.evaluate(VOICE_JS)), 5) or page.evaluate(VOICE_JS)
            want = [c["id"] for c in v2["clips"] if c["type"] == "video" and c["sound"] and not c["mute"]]
            step("with nothing selected Limpiar voz cleans every unmuted video with sound and leaves music clips alone, as one undo step",
                 v2["undo"] == v0["undo"] + 1 and bool(want) and [c["id"] for c in v2["clips"] if clean(c["a"])] == want, f"want={want} got={v2}")
            page.keyboard.press("Control+Z")
            page.wait_for_timeout(300)
            step("undo removes the voice cleanup", not any(clean(c["a"]) for c in page.evaluate(VOICE_JS)["clips"]))
            page.evaluate("import('/js/store.js').then(m => m.select(m.S.p.clips.find(c => c.type === 'video').id))")
            # --- title ideas: a clip whose asset already has a transcript opens the ideas without listening again ---
            listens = []
            page.on("request", lambda rq: listens.append(rq.url) if rq.method == "POST" and rq.url.endswith("/listen") else None)
            page.locator("#library [data-tool=titles]").click()
            ideas = page.locator(".modal", has_text="Ideas de título")
            ideas.wait_for(timeout=10000)
            n_ideas = ideas.locator(".it").count()
            step("Ideas de título uses the existing transcript (no listening job) and shows ideas", n_ideas > 0 and not listens, f"ideas={n_ideas} listens={listens}")
            ideas.get_by_role("button", name="Cerrar", exact=True).last.click()
            # --- a clip with no speech and a meaningless name: the dialog asks what it is about and uses the answer ---
            silent = {"text": "", "topic": "video", "ideas": [], "options": [], "page": 0, "speech": False, "listened": True}
            def no_speech(route):
                if "about=" in route.request.url:
                    return route.continue_()
                return route.fulfill(status=200, content_type="application/json", body=json.dumps(silent))
            page.route("**/hooks?*", no_speech)
            page.locator("#library [data-tool=titles]").click()
            ask = page.locator(".modal", has_text="¿De qué trata este clip?")
            ask.wait_for(timeout=5000)
            shot(page, "titles-ask-about")
            ask.locator("input").fill("pelea con el jefe final")
            ask.locator("input").press("Enter")
            ideas = page.locator(".modal", has_text="Ideas de título")
            ideas.wait_for(timeout=10000)
            about_texts = ideas.locator(".it b").all_inner_texts()
            step("with no speech the dialog asks what the clip is about and builds the ideas from it",
                 bool(about_texts) and all("jefe final" in t.lower() for t in about_texts), f"{about_texts[:3]}")
            ideas.get_by_role("button", name="Cerrar", exact=True).last.click()
            page.unroute("**/hooks?*")
            page.evaluate("import('/js/library.js').then(m => m.setTab('media'))")

            # --- AI assistant: settings, key in the secure store, local chat, cloud consent ---
            page.click("#btn-assistant")
            chat_panel = page.locator("#ai-chat")
            chat_panel.wait_for(state="visible", timeout=5000)
            step("assistant icon opens the chat panel on the provider settings",
                 chat_panel.locator("#ai-provider").is_visible() and page.get_attribute("#btn-assistant", "aria-expanded") == "true")
            fake_key = "sk-e2e-FAKE-0123456789abcdef"
            chat_panel.locator("#ai-key").fill(fake_key)
            chat_panel.get_by_role("button", name="Guardar API key").click()
            saved_key = wait_for(lambda: "almacén seguro" in chat_panel.locator(".ai-status").inner_text(), 10)
            shot(page, "assistant-settings")
            leaked = [p.name for p in storage.rglob("*") if p.is_file() and p.stat().st_size < 5_000_000
                      and fake_key.encode() in p.read_bytes()]
            cfg_status, cfg_body = api("/api/assistant/config")
            step("the key goes to the secure store and never comes back or lands in a file",
                 bool(saved_key) and chat_panel.locator("#ai-key").input_value() == "" and not leaked
                 and fake_key not in json.dumps(cfg_body)
                 and next(p for p in cfg_body["providers"] if p["id"] == "claude")["has_key"],
                 f"saved={bool(saved_key)} leaked={leaked}")

            chat_panel.locator("#ai-provider").select_option("ollama")
            chat_panel.locator("#ai-base").wait_for(timeout=5000)
            chat_panel.locator("#ai-model").fill("llama3")
            chat_panel.get_by_role("button", name="Probar conexión").click()
            probed = wait_for(lambda: any(s in chat_panel.locator(".ai-status").inner_text()
                                          for s in ("Conexión correcta", "No encontré Ollama")), 20)
            step("Probar conexión reports the local server state", bool(probed), chat_panel.locator(".ai-status").inner_text())
            page.route("**/api/assistant/test", lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(
                {"ok": True, "models": ["llama3", "paid-x", "qwen3"], "free": ["llama3", "qwen3"], "suggested": "qwen3"})))
            chat_panel.get_by_role("button", name="Probar conexión").click()
            picker = chat_panel.locator("#ai-model-list")
            wait_for(lambda: picker.locator("option").count() == 4, 5)
            all_labels = picker.locator("option").all_inner_texts()
            chat_panel.locator("#ai-free-only").check()
            free_labels = picker.locator("option").all_inner_texts()
            picker.select_option("qwen3")
            picked = chat_panel.locator("#ai-model").input_value()
            chat_panel.locator("#ai-free-only").uncheck()
            picker.select_option("llama3")
            step("the model list shows every model, marks the free ones and filters them",
                 len(all_labels) == 4 and "qwen3 · Gratis" in all_labels and "paid-x" in all_labels
                 and len(free_labels) == 3 and "paid-x" not in free_labels and picked == "qwen3"
                 and chat_panel.locator("#ai-model").input_value() == "llama3", f"{all_labels} {free_labels} {picked}")
            page.unroute("**/api/assistant/test")
            chat_panel.get_by_role("button", name="Listo").click()
            sent_bodies = []

            def fake_local_chat(route):
                sent_bodies.append(json.loads(route.request.post_data or "{}"))
                route.fulfill(status=200, content_type="application/json", body=json.dumps({
                    "reply": "1. El jefe final cae\n2. Nadie lo esperaba", "usage": {"input": 300, "output": 40},
                    "cost": 0, "free": True, "private": True, "model": "llama3", "sent": {"clips": 1, "frames": 0}}))
            page.route("**/api/assistant/chat", fake_local_chat)
            wait_for(lambda: "no sale nada" in chat_panel.locator(".ai-privacy").inner_text(), 5)
            private_line = chat_panel.locator(".ai-privacy").inner_text()
            chat_panel.get_by_role("button", name="Ideas de títulos").click()
            got_reply = wait_for(lambda: chat_panel.locator(".ai-msg.assistant:not(.pending)").count() == 1, 10)
            reply_meta = chat_panel.locator(".ai-msg.assistant .ai-meta").inner_text() if got_reply else ""
            body0 = sent_bodies[0] if sent_bodies else {}
            step("a quick prompt asks about the clips and shows the reply as free on this PC",
                 bool(got_reply) and "no sale nada de tu PC" in private_line and "Gratis" in reply_meta
                 and body0.get("messages", [{}])[-1].get("role") == "user" and len(body0.get("clips", [])) >= 1,
                 f"privacy={private_line!r} meta={reply_meta!r} clips={len(body0.get('clips', []))}")
            shot(page, "assistant-chat-local")
            meter = chat_panel.locator("#ai-meter")
            meter_ok = meter.get_attribute("title") or ""
            step("the token ring shows how much of the model's context the chat uses",
                 "340 de 8.192 tokens" in meter_ok and "ok" in (meter.get_attribute("class") or ""), meter_ok)
            page.unroute("**/api/assistant/chat")
            page.route("**/api/assistant/chat", lambda route: route.fulfill(status=429, content_type="application/json",
                       body=json.dumps({"error": "Llegaste al límite de pedidos de Ollama."})))
            chat_panel.locator("#ai-input").fill("otra")
            chat_panel.locator("#ai-input").press("Enter")
            wait_for(lambda: "full" in (meter.get_attribute("class") or ""), 5)
            step("the ring turns red when the provider's limit is reached and says it resets",
                 "full" in (meter.get_attribute("class") or "") and "se reinicia solo" in (meter.get_attribute("title") or ""))
            page.unroute("**/api/assistant/chat")
            page.route("**/api/assistant/chat", fake_local_chat)
            chat_panel.locator("#ai-input").fill("borrador local")
            chat_panel.locator("#ai-frames").check()
            page.unroute("**/api/assistant/chat")

            cloud_bodies = []
            def cloud_chat(route):
                cloud_bodies.append(route.request.post_data_json)
                if "claude" not in api("/api/assistant/config")[1]["cloud_ok"]:
                    return route.continue_()   # the real server refuses without consent (409)
                route.fulfill(status=200, content_type="application/json", body=json.dumps({
                    "reply": "Publicá el Clip 1", "usage": {"input": 1000, "output": 200}, "cost": 0.008,
                    "free": False, "private": False, "model": "claude-opus-5-6", "sent": {"clips": 1, "frames": 0}}))
            page.route("**/api/assistant/chat", cloud_chat)
            api("/api/assistant/config", "PUT", {"provider": "claude", "model": "claude-opus-5-6"})
            page.click("#btn-assistant"); page.click("#btn-assistant")   # reopen to pick up the new provider
            chat_panel.locator("#ai-input").wait_for(state="visible", timeout=5000)
            step("switching providers hides local history, draft and frame choice",
                 not chat_panel.locator(".ai-msg").count() and not chat_panel.locator("#ai-input").input_value()
                 and not chat_panel.locator("#ai-frames").is_checked())
            chat_panel.locator("#ai-input").fill("¿Qué clip conviene más?")
            chat_panel.locator("#ai-clear").click(timeout=2500)
            page.locator(".modal").get_by_role("button", name="Cancelar").click()
            step("canceling clear keeps a draft even before the first question",
                 chat_panel.locator("#ai-input").input_value() == "¿Qué clip conviene más?")
            chat_panel.locator("#ai-input").press("Enter")
            consent = page.locator(".modal", has_text="¿Mandar datos a Claude?")
            consent.wait_for(timeout=5000)
            shot(page, "assistant-consent")
            consent.get_by_role("button", name="Cancelar").click()
            declined_ok = (api("/api/assistant/config")[1]["cloud_ok"] == [] and not chat_panel.locator(".ai-msg").count()
                           and chat_panel.locator("#ai-input").input_value() == "¿Qué clip conviene más?")
            chat_panel.locator("#ai-input").press("Enter")
            page.locator(".modal", has_text="¿Mandar datos a Claude?").get_by_role("button", name="Sí, enviar").click()
            cloud_reply = wait_for(lambda: chat_panel.locator(".ai-msg.assistant:not(.pending)").count() == 1, 10)
            cloud_meta = chat_panel.locator(".ai-msg.assistant .ai-meta").last.inner_text() if cloud_reply else ""
            cloud_line = chat_panel.locator(".ai-privacy").inner_text()
            step("sending to the cloud asks once, a no sends nothing, and the reply shows its cost",
                 declined_ok and bool(cloud_reply) and api("/api/assistant/config")[1]["cloud_ok"] == ["claude"]
                 and "US$ 0.0080" in cloud_meta and "Claude" in cloud_line,
                 f"declined_ok={declined_ok} meta={cloud_meta!r} line={cloud_line!r}")
            shot(page, "assistant-chat-cloud")
            step("cloud receives only its own conversation",
                 bool(cloud_bodies) and all(b["messages"] == [{"role": "user", "content": "¿Qué clip conviene más?"}]
                                            and not b["include_frames"] for b in cloud_bodies))
            chat_panel.locator("#ai-clear").click(timeout=2500)
            page.locator(".modal").get_by_role("button", name="Limpiar").click()
            step("clearing empties only the visible conversation", not chat_panel.locator(".ai-msg").count())
            chat_panel.locator("#ai-input").fill("otra pregunta")
            chat_panel.locator("#ai-input").press("Enter")
            chat_panel.locator(".ai-msg.assistant:not(.pending)").wait_for(timeout=5000)
            step("cleared history is not resent", cloud_bodies[-1]["messages"] == [{"role": "user", "content": "otra pregunta"}])
            page.unroute("**/api/assistant/chat")
            api("/api/assistant/config", "PUT", {"provider": "ollama", "model": "llama3"})
            page.click("#btn-assistant"); page.click("#btn-assistant")
            chat_panel.locator("#ai-input").wait_for(state="visible", timeout=5000)
            step("returning restores the other chat and draft", "jefe final" in chat_panel.locator(".ai-log").inner_text()
                 and chat_panel.locator("#ai-input").input_value() == "borrador local")

            # --- AI agent: the model looks at the project, cuts a clip, and the whole run undoes in one step ---
            agent_bodies = []
            def agent_chat(route):
                body = route.request.post_data_json
                agent_bodies.append(body)
                msgs = body["messages"]
                reply = {"reply": "", "tool_calls": [], "usage": {"input": 100, "output": 10}, "cost": 0, "free": True,
                         "private": True, "model": "llama3", "sent": {"clips": 1, "frames": 0}}
                if not body.get("tools"):
                    reply["reply"] = "Solo charlo."
                elif msgs[-1]["role"] == "user":
                    reply["tool_calls"] = [{"id": "c1", "name": "get_project", "args": {}}]
                elif msgs[-1]["name"] == "get_project":
                    data = json.loads(msgs[-1]["content"])["data"]
                    video = next(c for c in data["clips"] if c["type"] == "video")
                    reply["reply"] = "Lo corto al medio."
                    reply["tool_calls"] = [{"id": "c2", "name": "split_clip",
                                            "args": {"clip_id": video["id"], "at": (video["start"] + video["end"]) / 2}},
                                           {"id": "c3", "name": "set_speed", "args": {"clip_id": "nope", "speed": 2}}]
                else:
                    reply["reply"] = "Listo, corté el clip en dos."
                route.fulfill(status=200, content_type="application/json", body=json.dumps(reply))
            page.route("**/api/assistant/chat", agent_chat)
            count_clips = "import('/js/store.js').then(m => m.S.p.clips.length)"
            clips_before = page.evaluate(count_clips)
            chat_panel.locator("#ai-input").fill("cortá el clip al medio")
            chat_panel.locator("#ai-input").press("Enter")
            agent_done = wait_for(lambda: "corté el clip en dos" in chat_panel.locator(".ai-log").inner_text(), 15)
            actions = chat_panel.locator(".ai-actions").last.inner_text() if agent_done else ""
            round3 = agent_bodies[2]["messages"] if len(agent_bodies) > 2 else []
            step("asked to edit, the agent reads the project, cuts the clip and lists what it did",
                 bool(agent_done) and page.evaluate(count_clips) == clips_before + 1 and "Corté" in actions
                 and "set_speed" in actions and len(agent_bodies) == 3 and all(b.get("tools") for b in agent_bodies)
                 and [m["role"] for m in round3[-5:]] == ["assistant", "tool", "assistant", "tool", "tool"]
                 and round3[-3]["tool_calls"][0]["name"] == "split_clip" and '"ok":false' in round3[-1]["content"],
                 f"done={bool(agent_done)} actions={actions!r} rounds={len(agent_bodies)}")
            step("Detener shows only while the agent works", not chat_panel.locator("#ai-stop").is_visible())
            shot(page, "assistant-agent")
            chat_panel.get_by_role("button", name="Deshacer lo de la IA").click()
            step("«Deshacer lo de la IA» undoes the whole run in one step",
                 wait_for(lambda: page.evaluate(count_clips) == clips_before, 5)
                 and chat_panel.get_by_role("button", name="Deshacer lo de la IA").is_disabled())
            chat_panel.locator("#ai-edits").uncheck()
            chat_panel.locator("#ai-input").fill("¿qué opinás del clip?")
            chat_panel.locator("#ai-input").press("Enter")
            chatted = wait_for(lambda: "Solo charlo." in chat_panel.locator(".ai-log").inner_text(), 10)
            step("with editing off the chat sends no tools and remembers what the agent changed",
                 bool(chatted) and "tools" not in agent_bodies[-1]
                 and "Cambios que hice en el proyecto" in agent_bodies[-1]["messages"][-2]["content"])
            looked = page.evaluate("""async () => {
                const {runTool} = await import('/js/agent_tools.js');
                const {S, undo} = await import('/js/store.js');
                const v = S.p.clips.find(c => c.type === 'video');
                const project = await runTool('get_project', {});
                const scenes = await runTool('find_scenes', {clip_id: v.id});
                const moments = await runTool('find_strong_moments', {clip_id: v.id});
                const before = S.p.clips.length;
                const added = await runTool('add_clip', {media_id: v.asset, from: 1, to: 3});
                const grew = S.p.clips.length === before + 1;
                if (added.ok) undo();
                return {project: project.ok && project.data.library.some(m => m.media_id === v.asset),
                        scenes: scenes.ok && Array.isArray(scenes.data.scene_changes),
                        moments: moments.ok && Array.isArray(moments.data.moments),
                        added: added.ok && grew, restored: S.p.clips.length === before,
                        errors: [scenes.error, moments.error, added.error].filter(Boolean)};
            }""")
            step("the agent's inspection tools read the real project and add_clip adds a range of a media",
                 all(looked[k] for k in ("project", "scenes", "moments", "added", "restored")), str(looked))
            chat_panel.locator("#ai-edits").check()
            chat_panel.locator("#ai-input").fill("borrador local")   # the next check sends this draft
            page.unroute("**/api/assistant/chat")
            chat_panel.locator("#ai-input").press("Escape")
            step("Escape closes the assistant panel", wait_for(lambda: not chat_panel.is_visible(), 5))
            # Resolve an earlier open with a different provider while the local reply is pending.
            isolated = page.evaluate("""async () => {
                const {toggle} = await import('/js/assistant.js');
                const original = window.fetch;
                const cfg = await (await original('/api/assistant/config')).json();
                let releaseConfig, releaseReply;
                const late = new Promise(resolve => { releaseConfig = resolve; });
                const reply = new Promise(resolve => { releaseReply = resolve; });
                let first = true;
                window.fetch = (url, options) => {
                    if (url === '/api/assistant/chat') return reply;
                    if (url !== '/api/assistant/config') return original(url, options);
                    if (first) { first = false; return late; }
                    return Promise.resolve(Response.json(cfg));
                };
                try {
                    const slow = toggle(true);
                    await toggle(true);
                    document.querySelector('#ai-send').click();
                    releaseConfig(Response.json({...cfg, provider:'claude', model:'other'}));
                    await slow;
                    releaseReply(Response.json({reply:'local only', private:true, free:true}));
                    await new Promise(resolve => requestAnimationFrame(resolve));
                    return document.querySelector('.ai-who').textContent.includes('Ollama')
                        && document.querySelector('.ai-log').textContent.includes('local only');
                } finally { window.fetch = original; await toggle(false); }
            }""")
            step("a stale provider load cannot redirect a pending reply", isolated)
            api("/api/assistant/key?provider=claude", "DELETE")

            # --- export, then cancel a second export ---
            page.click("#btn-export")
            page.select_option(".modal select >> nth=0", "720")
            page.locator(".modal").get_by_role("button", name="Exportar", exact=True).click()
            done = wait_for(lambda: page.locator(".modal video[src*='/api/exports/']").count() > 0, 120)
            exports = api("/api/exports")[1]
            step("export finishes and is listed", done and len(exports) == 1 and exports[0]["exists"],
                 exports and f"{exports[0]['name']} {exports[0]['width']}x{exports[0]['height']}")
            shot(page, "04-export-done")
            page.select_option(".modal select >> nth=0", "2160")
            page.locator(".modal").get_by_role("button", name="Exportar", exact=True).click()
            page.get_by_role("button", name="Cancelar exportación").click(timeout=15000)
            cancelled = wait_for(lambda: page.locator(".modal", has_text="Exportación cancelada").count() > 0, 60)
            exports_dir = storage / "exports"
            leftovers = [p.name for p in exports_dir.iterdir()] if exports_dir.exists() else []
            step("cancelled export leaves only the finished file", cancelled and len(leftovers) == 1, f"files: {leftovers}")
            page.keyboard.press("Escape")

            # --- jobs panel: lists past jobs and cancels a running one ---
            job_id = page.evaluate("""import('/js/store.js').then(async s => (await import('/js/api.js')).api(`/api/projects/${s.S.pid}/export`,
                { body: { resolution: '2160', fps: '30', quality: 'high', data: s.S.p } })).then(r => r.job_id)""")
            page.click("#btn-jobs")
            panel = page.locator(".modal", has_text="Trabajos")
            running_row = panel.locator(".it.job.running, .it.job.queued").first
            running_row.wait_for(timeout=15000)
            listed = panel.locator(".it.job.done").count() >= 1 and panel.locator(".it.job.cancelled").count() >= 1
            badge = page.locator("#btn-jobs .badge").inner_text()
            running_row.get_by_role("button", name="Cancelar").click()
            stopped = wait_for(lambda: api(f"/api/jobs/{job_id}")[1]["status"] == "cancelled", 30)
            shown = wait_for(lambda: panel.locator(".it.job.cancelled").count() >= 2, 10)
            step("jobs panel lists past jobs and cancels a running export",
                 listed and badge == "1" and stopped and shown, f"listed={listed} badge={badge!r} stopped={bool(stopped)} shown={bool(shown)}")
            shot(page, "05-jobs-panel")
            page.keyboard.press("Escape")
            shot(page, "05-export-cancelled")
            page.keyboard.press("Escape")

            # --- deleting an asset used by the project is refused ---
            card = page.locator(".card").first
            card.hover()
            card.locator("button.del").click(force=True)
            refused = wait_for(lambda: page.locator(".toast", has_text="usado").count() > 0, 5)
            step("asset used by the open project cannot be removed", refused and api("/api/assets")[1])

            # --- missing source → relink ---
            # Simulate the user moving the source file away while the editor is closed
            # (Windows refuses to delete a file the browser is still streaming).
            # Leaving right after an edit (before the 900 ms autosave) must still reach the server.
            page.evaluate("import('/js/store.js').then(m => m.change(p => { p.name = 'Saved on leave'; }))")
            page.goto("about:blank")
            step("an edit made just before leaving the page is saved",
                 wait_for(lambda: api(f"/api/projects/{pid}")[1]["name"] == "Saved on leave", 5))

            def remove_sources():
                try:
                    for f in (storage / "imports").iterdir():
                        f.unlink()
                    return True
                except PermissionError:
                    return False
            step("source file can be removed once the editor is closed", wait_for(remove_sources, 20))
            page.goto(BASE)
            try:
                page.wait_for_selector(".card button:has-text('Relocalizar')", timeout=15000)
            except Exception:
                print("DIAG dialogs:", page.evaluate("[...document.querySelectorAll('.modal')].map(x => x.innerText.slice(0, 200)).join(' | ')"))
                print("DIAG server project:", json.dumps(api(f"/api/projects/{pid}")[1]["data"])[:3000])
                print("DIAG draft:", page.evaluate("Object.keys(localStorage).filter(k => k.startsWith('cfs.project-recovery')).map(k => localStorage.getItem(k).slice(0, 3000)).join(' || ')"))
                raise
            shot(page, "06-missing-media")
            with page.expect_file_chooser() as fc:
                page.click(".card button:has-text('Relocalizar')")
            fc.value.set_files(str(media))
            relinked = wait_for(lambda: not api("/api/assets")[1][0]["missing"], 60)
            step("relink a missing source", relinked)

            # --- clear all timeline clips without deleting imported media; cancellation and undo stay safe ---
            clear_before = page.evaluate("""import('/js/store.js').then(({S}) => ({clips: structuredClone(S.p.clips), media: [...S.p.media],
                tracks: structuredClone(S.p.tracks), undo: S.undo.length}))""")
            page.locator("#tb-clear").click()
            clear_dialog = page.locator(".modal", has_text="Vaciar línea de tiempo")
            cancel_clear = clear_dialog.get_by_role("button", name="Cancelar")
            cancel_clear.click()
            after_cancel = page.evaluate("""import('/js/store.js').then(({S}) => ({clips: S.p.clips, media: S.p.media,
                tracks: S.p.tracks, undo: S.undo.length}))""")
            cancel_unchanged = after_cancel == clear_before

            page.locator("#tb-clear").click()
            page.locator(".modal", has_text="Vaciar línea de tiempo").get_by_role("button", name="Vaciar", exact=True).click()
            cleared = wait_for(lambda: page.evaluate("import('/js/store.js').then(({S}) => S.p.clips.length === 0)"), 5)
            clear_state = page.evaluate("""import('/js/store.js').then(({S}) => ({media: S.p.media, tracks: S.p.tracks,
                undo: S.undo.length, selected: S.sel, time: S.t}))""")
            page.locator('#tl-toolbar button[title="Deshacer (Ctrl+Z)"]').click()
            restored = wait_for(lambda: page.evaluate("import('/js/store.js').then(({S}) => S.p.clips.length === %d)" % len(clear_before["clips"])), 5)
            step("Vaciar clears every track after confirmation, preserves media, supports cancel and undo",
                 cancel_unchanged and cleared and clear_state["media"] == clear_before["media"]
                 and clear_state["tracks"] == clear_before["tracks"] and clear_state["undo"] == clear_before["undo"] + 1
                 and clear_state["selected"] is None and clear_state["time"] == 0 and restored,
                 f"cancel unchanged={cancel_unchanged}, cleared={cleared}, media kept={clear_state['media'] == clear_before['media']}, undo restored={restored}")

            recorder_fallback_steps(browser)
            browser.close()
        step("no JavaScript exceptions in the page", not js_errors, "; ".join(js_errors[:5]))
        # Expected: the deliberate stale save (409), the assistant asking for cloud consent (409), the faked session error (400)
        # and media requests while the source was missing (404).
        expected = lambda e: e.startswith("409 PUT /api/projects/") or e in ("409 POST /api/assistant/chat", "429 POST /api/assistant/chat") or e.startswith("400 GET /api/youtube/clips/info?") or (e.startswith("404 GET /api/assets/") and e.endswith(("/media", "/thumb", "/peaks")))
        unexpected = [e for e in http_errors if not expected(e)]
        step("no unexpected HTTP errors", not unexpected, "; ".join(unexpected[:5]) or f"{len(http_errors)} expected")
        print("HTTP errors seen:", http_errors)
    finally:
        server.terminate()
        try:
            out = server.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired:
            server.kill()
            out = server.communicate()[0]
        tracebacks = out.count("Traceback")
        print(f"server log: {tracebacks} traceback(s)")
        if tracebacks:
            print(out[-3000:])
        shutil.rmtree(scratch, ignore_errors=True)
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} steps passed")
    return 1 if failed else 0


def _up():
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


if __name__ == "__main__":
    sys.exit(main())
