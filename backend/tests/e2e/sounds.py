"""Run directly with Playwright and Edge against disposable local storage."""
import os
import sys
import tempfile
import wave
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server


def check(page, port, storage):
    page.set_default_timeout(8000)
    page.route("**/api/update/check*", lambda route: route.fulfill(json={}))
    page.goto(f"http://127.0.0.1:{port}")
    page.click("#tour-skip")
    page.click('[data-tab="sounds"]')
    page.get_by_label("Sonido", exact=True).select_option("boing")
    page.get_by_text("Escuchar", exact=True).click()
    page.wait_for_function("document.querySelector('audio[aria-label]')?.currentTime > 0")
    with page.expect_download() as event:
        page.get_by_text("Descargar WAV", exact=True).click()
    assert event.value.suggested_filename == "boing.wav"
    path = Path(storage) / "saved.wav"
    event.value.save_as(path)
    with wave.open(str(path)) as audio:
        assert audio.getframerate() == 48000 and audio.getnframes() > 0
    page.evaluate("async () => { window.store = (await import('/js/store.js')).S; store.t = 2; }")
    assert not page.evaluate("store.p.clips.length")
    page.get_by_text("Agregar sonido", exact=True).click()
    page.wait_for_function("store.p.clips.length === 1")
    assert page.evaluate("""() => {
        const c = store.p.clips[0];
        return c.start === 2 && c.type === 'audio' && store.p.tracks.some(t =>
            t.id === c.track && t.name === 'Efectos') &&
            document.querySelector('audio[aria-label]').src.endsWith('/assets/' + c.asset + '/media');
    }""")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as storage, sync_playwright() as pw:
        os.environ["CLIPFORGE_STORAGE"] = storage
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from app.main import app

        with make_server("127.0.0.1", 0, app, threaded=True) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                check(browser.new_page(), server.server_port, storage)
                print("PASS preview, WAV download and timeline insertion")
            finally:
                browser.close()
                server.shutdown()
