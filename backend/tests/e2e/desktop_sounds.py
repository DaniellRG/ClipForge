"""Run directly on Windows with pywebview. Only the hidden renderer runs, without global hotkeys."""
import os
import sys
import tempfile
import time
import wave
from pathlib import Path
from threading import Thread


def wait_for(probe):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        if probe():
            return
        time.sleep(.1)
    raise AssertionError(f"Timed out waiting for {probe.__name__}")


def check(window, root):
    js = window.evaluate_js
    window.events.loaded.wait(15)
    wait_for(lambda: js("!!document.querySelector('#tour-skip')"))
    js("document.querySelector('#tour-skip').click()")
    js("document.querySelector('[data-tab=sounds]').click()")
    wait_for(lambda: js("!!document.querySelector('select[aria-label=Sonido]')"))
    js("document.querySelector('select[aria-label=Sonido]').value = 'boing'")
    js("Array.from(document.querySelectorAll('button')).find(b => b.textContent.trim() === 'Descargar WAV').click()")

    def downloaded():
        return any((root / 'exports').glob('*.wav'))

    wait_for(downloaded)
    output, = (root / 'exports').glob('*.wav')
    wait_for(lambda: js(f"document.body.innerText.includes('{output.name}')"))
    source, = (root / 'imports').glob('sfx_boing*.wav')
    assert output.read_bytes() == source.read_bytes()
    with wave.open(str(output)) as wav:
        assert wav.getframerate() == 48000 and wav.getnchannels() == 2
        assert any(wav.readframes(wav.getnframes()))
    # Let the editor finish its debounced media save before closing the window.
    time.sleep(1.5)
    print("PASS WebView2 saved", output.name, output.stat().st_size, "bytes")


def run(root):
    os.environ["CLIPFORGE_STORAGE"] = str(root)
    os.environ["WEBVIEW2_USER_DATA_FOLDER"] = str(root / "profile")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    import webview
    from waitress import create_server
    from app.desktop import _desktop_main

    app = _desktop_main().app
    server = create_server(app, host="127.0.0.1", port=0)
    Thread(target=server.run, daemon=True).start()
    window = webview.create_window("Sound test", f"http://127.0.0.1:{server.effective_port}",
                                   hidden=True, min_size=(1000, 650))
    errors = []

    def exercise():
        try:
            check(window, root)
        except Exception as error:
            errors.append(error)
        finally:
            window.destroy()

    try:
        webview.start(exercise, gui="edgechromium", storage_path=str(root / "webview"), private_mode=False)
    finally:
        server.close()
        # WebView2 subprocesses briefly retain handles after the window closes.
        time.sleep(2)
    if errors:
        raise errors[0]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as storage:
        run(Path(storage))
