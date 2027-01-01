"""Run directly with Playwright and Edge. Each launch uses a new loopback origin."""
import os
import sys
import tempfile
from multiprocessing import Pipe, Process
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server


def serve(version, ready):
    from app.desktop import _desktop_main

    main = _desktop_main()
    main.__version__ = version
    with make_server("127.0.0.1", 0, main.app, threaded=True) as server:
        ready.send(server.server_port)
        server.serve_forever()


@contextmanager
def launch(browser, version):
    reader, writer = Pipe(duplex=False)
    server = Process(target=serve, args=(version, writer))
    server.start()
    try:
        assert reader.poll(20), "desktop server failed to start"
        port = reader.recv()
        page = browser.new_page()
        page.set_default_timeout(6000)
        fixture = """export const WHATS_NEW = {
          '1.0.99': [{target:'#btn-help', title:'Fixture tool', text:'Fixture summary'}],"""
        source = (BACKEND / "app/static/js/tour_steps.js").read_text(encoding="utf8")
        page.route("**/js/tour_steps.js", lambda route: route.fulfill(
            content_type="text/javascript", body=source.replace("export const WHATS_NEW = {", fixture)))
        try:
            page.goto(f"http://127.0.0.1:{port}")
            page.wait_for_function("localStorage.getItem('cfs.last')")
            page.wait_for_timeout(1100)
            yield page
        finally:
            page.context.close()
    finally:
        server.terminate()
        server.join()
        reader.close()
        writer.close()


def check(browser):
    with launch(browser, "1.0.27") as page:
        assert "Bienvenido" in page.inner_text("#tour")
        page.click("#tour-skip")
        assert not page.locator("#tour").count()
    with launch(browser, "1.0.27") as page:
        assert not page.locator("#tour").count(), "welcome repeated after skip on a new port"
    with launch(browser, "1.0.28") as page:
        assert not page.locator("#tour").count()
        page.click("#btn-help")
        page.locator(".modal").get_by_role("button", name="Ver tutorial").click()
        assert "Bienvenido" in page.inner_text("#tour")
        page.keyboard.press("Escape")
    with launch(browser, "1.0.29") as page:
        text = page.inner_text("#tour")
        assert "Exportación simplificada" in text
        page.click("#tour-next")
        assert "Sonidos" in page.inner_text("#tour")
    with launch(browser, "1.0.30") as page:
        assert "Sonidos renovados" in page.inner_text("#tour")
    with launch(browser, "1.0.30") as page:
        assert not page.locator("#tour").count(), "1.0.30 notice repeated"
    with launch(browser, "1.0.31") as page:
        assert "Exportar → Codificación" in page.inner_text("#tour")
    with launch(browser, "1.0.31") as page:
        assert not page.locator("#tour").count(), "1.0.31 notice repeated"
    with launch(browser, "1.0.99") as page:
        assert "Fixture summary" in page.inner_text("#tour")
        spot = page.locator("#tour .tour-spot").bounding_box()
        button = page.locator("#btn-help").bounding_box()
        for axis in ("x", "y"):
            assert abs(spot[axis] - button[axis]) < 12
        # Exit with the notice open.
    for version in ("1.0.99", "1.0.98", "1.0.100"):
        with launch(browser, version) as page:
            assert not page.locator("#tour").count(), version
    # Simulate a pre-marker installation with its original database.
    (Path(os.environ["CLIPFORGE_STORAGE"]) / "tour-version").unlink()
    with launch(browser, "1.0.27") as page:
        assert not page.locator("#tour").count()
    print("PASS fresh, skip, restart, maintenance, replay, anchored fixture, rollback, upgrade and legacy")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as storage, sync_playwright() as pw:
        os.environ["CLIPFORGE_STORAGE"] = storage
        BACKEND = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(BACKEND))
        check(pw.chromium.launch(channel="msedge", headless=True))
