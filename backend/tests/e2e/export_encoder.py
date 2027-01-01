"""Exercise the real export dialog and local renderer with an isolated browser profile."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


def exercise(browser, origin, screenshots):
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
    page.add_init_script("""localStorage.setItem('cfs.tour', JSON.stringify({welcome:true,seen:'99.0.0'}))""")
    page.goto(origin)
    page.wait_for_function("localStorage.getItem('cfs.last')")
    page.evaluate("""async () => {
        const { S } = await import('/js/store.js');
        S.settings.res = '480';
        S.p.clips = [{id:'s', track:S.p.tracks.find(t=>t.kind==='video').id,
            type:'shape', start:0, dur:1, x:.5, y:.5, scale:1, shape:{w:.5,h:.1,color:'#ffffff'}}];
    }""")
    page.locator("#btn-export").click()
    selector = page.get_by_label("Codificación", exact=True)
    expect(selector).to_have_value("auto")
    codecs = page.request.get(origin + "/api/encoders").json()["codecs"]
    h264 = next(c for c in codecs if c["id"] == "h264")
    hint = page.locator("#exp-mode-hint")
    for mode in ("auto", "gpu", "cpu"):
        selector.select_option(mode)
        expected = h264["software"] if mode == "cpu" else h264["hardware"]
        if mode == "auto" and not expected:
            expected = h264["software"]
        expect(hint).to_contain_text(expected or "no disponible")
        if screenshots:
            page.screenshot(path=screenshots / f"{mode}.png")
        if expected:
            with page.expect_request("**/api/projects/*/export") as req:
                page.locator(".mf").get_by_text("Exportar", exact=True).click()
            assert req.value.post_data_json["encoderMode"] == mode
            expect(page.locator(".modal video")).to_be_visible(timeout=30000)
            expect(page.locator(".modal")).to_contain_text("Listo · " + expected)
            print(mode, expected)
        page.locator(".mf").get_by_text("Cerrar", exact=True).click()
        page.locator("#btn-export").click()
        expect(selector).to_have_value(mode)
    page.close()


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    with TemporaryDirectory() as storage, sync_playwright() as pw:
        os.environ["CLIPFORGE_STORAGE"] = storage
        from app import main
        with make_server("127.0.0.1", 0, main.app, threaded=True) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                exercise(browser, f"http://127.0.0.1:{server.server_port}", Path(sys.argv[1]) if len(sys.argv) > 1 else None)
            finally:
                browser.close()
                server.shutdown()
