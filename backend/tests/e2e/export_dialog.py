"""Run with Python, Playwright, Edge and FFmpeg. All API responses stay local."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[2] / "app/static"


def check(browser, width, height, video, desktop):
    page = browser.new_page(viewport={"width": width, "height": height})
    page.set_default_timeout(5000)
    requests = []

    def respond(route):
        path = urlparse(route.request.url).path
        requests.append(path)
        if path == "/":
            route.fulfill(content_type="text/html", body='<link rel="stylesheet" href="/css/app.css"><div id="modal-root"></div>')
        elif path.endswith("/stream"):
            route.fulfill(path=video, content_type="video/mp4")
        elif path.startswith("/api/"):
            route.fulfill(json={"job_id": 1, "status": "done", "result": {"export_id": 7}})
        else:
            route.fulfill(path=STATIC / path.lstrip("/"))

    page.route("**/*", respond)
    page.goto("http://localhost/")
    page.evaluate("""async desktop => {
        const {S} = await import('/js/store.js');
        S.health = {desktopTour: desktop ? {existing:false} : null};
        S.pid = 1;
        S.p = {name:'Test', aspect:'9:16', clips:[{start:0, duration:1}]};
        (await import('/js/dialogs.js')).openExport();
    }""", desktop)
    footer = page.locator(".mf")
    folder = footer.get_by_text("Abrir carpeta")
    assert not folder.count()
    assert "Vista previa" not in page.locator(".modal").inner_text()
    footer.get_by_text("Exportar", exact=True).click()
    player = page.locator(".modal video")
    page.wait_for_function("document.querySelector('.modal video')?.videoWidth > 0")
    assert "/api/projects/1/preview" not in requests
    assert page.locator("a[href='/api/exports/7/download']").count() == int(not desktop)
    assert player.evaluate("v => v.controls && Math.abs(v.offsetWidth/v.offsetHeight - v.videoWidth/v.videoHeight) < .02")
    box = player.bounding_box()
    assert abs(box["x"] + box["width"]/2 - width/2) < 12, box
    assert max(box["width"], box["height"]) >= min(width * .8, height * .55), box
    assert box["y"] >= 0 and box["y"] + box["height"] <= footer.bounding_box()["y"] + 1, box
    assert footer.evaluate("el => el.scrollWidth <= el.clientWidth")
    with page.expect_request("**/api/open-exports-folder"):
        folder.click()
    print(width, video.stem, desktop, box)
    page.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        for size in ("360x640", "640x360"):
            video = Path(tmp) / f"{size}.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"color=size={size}", "-t", "1", "-c:v", "libx264", str(video)], check=True)
            for viewport in ((390, 680), (1440, 900)):
                check(browser, *viewport, video, True)
        check(browser, 1024, 768, video, False)
        browser.close()
