"""End-to-end check of the in-app updater in a real browser (Edge), against a local fake release feed.

Opt-in, not part of the default suite: needs Microsoft Edge and `pip install playwright`.
Run from the repository root:
    CLIPFORGE_E2E_PORT=8790 .venv/Scripts/python.exe backend/tests/e2e/updater_flow.py [screenshot_dir]
It starts its own server (throwaway CLIPFORGE_STORAGE, CLIPFORGE_UPDATE_DRY_RUN=1, so no installer ever runs)
and a fake GitHub feed on the next port. Exit code 0 only if every step passed.
"""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
PORT = int(os.environ.get("CLIPFORGE_E2E_PORT", "8790"))
FEED_PORT = PORT + 1
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
results = []

INSTALLER = b"MZ" + b"fake installer " * 200_000          # ~3 MB, streamed slowly so the progress bar is visible
NOTES = ("Notas de prueba.\n\n## Mejorado\n- Exportación **más rápida**\n\n## Corregido\n- Se perdía el clip al recortar\n\n"
         "## Arreglado\n- Error al abrir un archivo borrado\n- <img src=x onerror=\"window.__pwned=1\">sin HTML\n")


def step(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)


def wait_for(fn, timeout=30, every=0.25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(every)
    return None


def shot(page, name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"updater-{name}.png"))


def _up(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_fake_feed():
    feed_base = f"http://127.0.0.1:{FEED_PORT}"
    digest = hashlib.sha256(INSTALLER).hexdigest()
    release = {"tag_name": "v9.9.9", "body": NOTES, "assets": [
        {"name": "ClipForgeStudio-Setup.exe", "size": len(INSTALLER), "browser_download_url": feed_base + "/setup.exe"},
        {"name": "ClipForgeStudio-Setup.exe.sha256", "size": 90, "browser_download_url": feed_base + "/setup.exe.sha256"}]}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/feed":
                body = json.dumps(release).encode()
            elif self.path == "/setup.exe.sha256":
                body = f"{digest}  ClipForgeStudio-Setup.exe\n".encode()
            elif self.path == "/setup.exe":
                self.send_response(200)
                self.send_header("Content-Length", str(len(INSTALLER)))
                self.end_headers()
                step_size = len(INSTALLER) // 12
                try:
                    for i in range(0, len(INSTALLER), step_size):
                        self.wfile.write(INSTALLER[i:i + step_size])
                        self.wfile.flush()
                        time.sleep(0.25)
                except OSError:
                    pass
                return
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", FEED_PORT), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return server, feed_base + "/feed"


def post(path, body):
    req = urllib.request.Request(BASE + path, method="POST", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


def main():
    for port in (PORT, FEED_PORT):
        if _up(port):
            print(f"Port {port} busy")
            return 2
    scratch = Path(tempfile.mkdtemp(prefix="clipforge-updater-e2e-"))
    feed_server, feed_url = start_fake_feed()
    env = dict(os.environ, CLIPFORGE_STORAGE=str(scratch / "storage"), CLIPFORGE_PORT=str(PORT),
               CLIPFORGE_UPDATE_FEED=feed_url, CLIPFORGE_UPDATE_DRY_RUN="1")
    code = "import sys; from app import main, updates; updates.register(main.app); sys.exit(main.run())"
    server = subprocess.Popen([sys.executable, "-c", code], cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    js_errors, applies = [], []
    try:
        step("server ready", wait_for(lambda: _up(PORT), 30))
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)

            def new_page():
                ctx = browser.new_context(viewport={"width": 1280, "height": 800})
                page = ctx.new_page()
                page.on("pageerror", lambda e: js_errors.append(str(e)))
                page.on("request", lambda r: r.method == "POST" and r.url.endswith("/api/update/apply") and applies.append(json.loads(r.post_data or "{}")))
                page.goto(BASE)
                return ctx, page

            ctx, page = new_page()
            dialog = page.locator(".upd-modal")
            dialog.wait_for(timeout=15000)
            title = page.locator("#upd-title").inner_text()
            step("notes window opens on startup", title == "Nueva versión 9.9.9 disponible", title)
            headings = page.locator(".upd-sec h4").all_text_contents()
            step("notes grouped as Corregido / Arreglado / Mejorado", headings == ["Corregido", "Arreglado", "Mejorado"], str(headings))
            step("notes are plain text (no remote HTML)", page.locator(".upd-modal img").count() == 0 and not page.evaluate("window.__pwned"))
            labels = page.locator(".upd-modal .mf button").all_inner_texts()
            step("two buttons: Cerrar and Actualizar", labels == ["Cerrar", "Actualizar"], str(labels))
            step("Actualizar has initial focus", page.evaluate("document.activeElement.textContent") == "Actualizar")
            seen = set()
            for _ in range(5):
                page.keyboard.press("Tab")
                seen.add(page.evaluate("!!document.activeElement.closest('.upd-modal')"))
            step("focus stays trapped inside the window", seen == {True})
            shot(page, "1-notes")

            page.keyboard.press("Escape")
            step("Esc closes the notes window", dialog.count() == 0)
            page.evaluate("window.clipforgeUpdater.check()")
            step("manual check shows it again", wait_for(lambda: dialog.count() == 1, 10))
            page.click("button:has-text('Cerrar')")
            ctx.close()

            ctx, page = new_page()
            step("asks again on the next launch", wait_for(lambda: page.locator(".upd-modal").count() == 1, 15))
            page.click("button:has-text('Actualizar')")
            bar = page.locator("[role=progressbar]")
            bar.wait_for(timeout=10000)
            values = set()
            wait_for(lambda: values.add(int(bar.get_attribute("aria-valuenow") or 0)) or (50 <= max(values) < 100), 20, 0.1)
            step("progress bar advances with a percentage", any(0 < v < 100 for v in values) and "%" in page.locator(".upd-pct").inner_text(), str(sorted(values)))
            step("progress window offers Cancelar", page.locator("button:has-text('Cancelar')").count() == 1)
            shot(page, "2-progress")

            restart = wait_for(lambda: page.locator("button:has-text('Ahora')").count() == 1, 30)
            step("restart window appears when the download ends", restart)
            labels = page.locator(".upd-modal .mf button").all_inner_texts()
            step("restart window has Después and Ahora", labels == ["Después", "Ahora"], str(labels))
            step("restart window says it must restart", "reiniciarse" in page.locator(".upd-body").inner_text())
            shot(page, "3-restart")
            page.click("button:has-text('Después')")
            step("Después applies 'later' and closes", wait_for(lambda: applies == [{"when": "later"}] and page.locator(".upd-modal").count() == 0, 10), str(applies))

            page.evaluate("window.clipforgeUpdater.check()")
            page.locator("button:has-text('Actualizar')").wait_for(timeout=10000)
            page.click("button:has-text('Actualizar')")
            page.locator("button:has-text('Ahora')").wait_for(timeout=30000)
            page.click("button:has-text('Ahora')")
            step("Ahora applies 'now'", wait_for(lambda: applies[-1:] == [{"when": "now"}], 10), str(applies))
            step("Ahora shows the restarting message", wait_for(lambda: "Actualizando" in page.locator("#upd-title").inner_text(), 10))
            ctx.close()

            ctx, page = new_page()
            page.locator(".upd-modal").wait_for(timeout=15000)
            page.click("button:has-text('Actualizar')")
            page.locator("[role=progressbar]").wait_for(timeout=10000)
            time.sleep(0.6)
            page.click("button:has-text('Cancelar')")
            step("Cancelar closes the progress window", wait_for(lambda: page.locator(".upd-modal").count() == 0, 10))
            ctx.close()
            browser.close()
        step("no JavaScript exceptions in the page", not js_errors, "; ".join(js_errors[:5]))
    finally:
        feed_server.shutdown()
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


if __name__ == "__main__":
    sys.exit(main())
