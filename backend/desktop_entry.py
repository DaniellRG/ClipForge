import sys

from app.desktop import run


if __name__ == "__main__":
    try:
        sys.exit(run())
    except Exception as exc:
        message = f"ClipForge Studio no pudo iniciar.\n\n{exc}"
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, "ClipForge Studio", 0x10)
        else:
            print(message, file=sys.stderr)
        sys.exit(1)
