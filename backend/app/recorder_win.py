"""Win32 pieces of the screen recorder: monitors, global hotkey, REC overlay and start/stop tones.

Plain ctypes so nothing here ever takes focus away from a game. The module imports on every platform;
the Win32 libraries are only loaded when one of these features is actually used.
"""
import ctypes
import math
import re
import struct
import sys
import threading
import time
import wave
from pathlib import Path

OVERLAY_CLASS = "ClipForgeRecOverlay"

_MODIFIERS = {"ctrl": (0x2, "Ctrl"), "alt": (0x1, "Alt"), "shift": (0x4, "Shift"), "win": (0x8, "Win")}
_MOD_NOREPEAT = 0x4000
_WM_PAINT, _WM_CLOSE, _WM_DESTROY, _WM_QUIT, _WM_TIMER, _WM_HOTKEY = 0x000F, 0x0010, 0x0002, 0x0012, 0x0113, 0x0312
_WM_APP = 0x8000
_WM_SET_HOTKEY = _WM_APP + 1


# ---------------- hotkey text ----------------
def parse_hotkey(text):
    """'ctrl+alt+r' -> (modifier bits, virtual key, canonical text). Raises ValueError in Spanish."""
    invalid = ValueError("Atajo no válido. Usá algo como Ctrl+Alt+R o Alt+F10.")
    if not isinstance(text, str):
        raise invalid
    *mods, key = [part.strip() for part in text.split("+")]
    mods = [m.lower() for m in mods]
    if any(m not in _MODIFIERS for m in mods) or len(set(mods)) != len(mods):
        raise invalid
    key = key.upper()
    function = re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", key)
    if function:
        vk = 0x70 + int(function.group(1)) - 1
    elif re.fullmatch(r"[A-Z0-9]", key):
        if not mods:   # a bare letter would be swallowed everywhere in Windows
            raise ValueError("El atajo necesita Ctrl, Alt, Shift o Win junto a esa tecla.")
        vk = ord(key)
    else:
        raise invalid
    bits = 0
    for m in mods:
        bits |= _MODIFIERS[m][0]
    names = [name for m, (_, name) in _MODIFIERS.items() if m in mods]
    return bits, vk, "+".join(names + [key])


# ---------------- Win32 plumbing ----------------
def _libs():
    """Private DLL handles with explicit signatures (handles are pointer sized on 64-bit)."""
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    h = ctypes.c_void_p
    signatures = {
        user32: {
            "DefWindowProcW": (ctypes.c_ssize_t, [h, w.UINT, w.WPARAM, w.LPARAM]),
            "CreateWindowExW": (h, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, h, h, h, h]),
            "RegisterClassW": (w.ATOM, [h]),
            "DestroyWindow": (w.BOOL, [h]),
            "ShowWindow": (w.BOOL, [h, ctypes.c_int]),
            "UpdateWindow": (w.BOOL, [h]),
            "PostMessageW": (w.BOOL, [h, w.UINT, w.WPARAM, w.LPARAM]),
            "PostThreadMessageW": (w.BOOL, [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]),
            "PostQuitMessage": (None, [ctypes.c_int]),
            "GetMessageW": (w.BOOL, [h, h, w.UINT, w.UINT]),
            "PeekMessageW": (w.BOOL, [h, h, w.UINT, w.UINT, w.UINT]),
            "TranslateMessage": (w.BOOL, [h]),
            "DispatchMessageW": (ctypes.c_ssize_t, [h]),
            "SetTimer": (ctypes.c_size_t, [h, ctypes.c_size_t, w.UINT, h]),
            "KillTimer": (w.BOOL, [h, ctypes.c_size_t]),
            "InvalidateRect": (w.BOOL, [h, h, w.BOOL]),
            "BeginPaint": (h, [h, h]),
            "EndPaint": (w.BOOL, [h, h]),
            "GetClientRect": (w.BOOL, [h, h]),
            "FillRect": (ctypes.c_int, [h, h, h]),
            "DrawTextW": (ctypes.c_int, [h, w.LPCWSTR, ctypes.c_int, h, w.UINT]),
            "SetLayeredWindowAttributes": (w.BOOL, [h, w.DWORD, w.BYTE, w.DWORD]),
            "SetWindowDisplayAffinity": (w.BOOL, [h, w.DWORD]),
            "SetWindowRgn": (ctypes.c_int, [h, h, w.BOOL]),
            "EnumDisplayMonitors": (w.BOOL, [h, h, h, w.LPARAM]),
            "GetMonitorInfoW": (w.BOOL, [h, h]),
            "RegisterHotKey": (w.BOOL, [h, ctypes.c_int, w.UINT, w.UINT]),
            "UnregisterHotKey": (w.BOOL, [h, ctypes.c_int]),
        },
        gdi32: {
            "CreateSolidBrush": (h, [w.DWORD]),
            "CreateRoundRectRgn": (h, [ctypes.c_int] * 6),
            "CreateFontW": (h, [ctypes.c_int] * 5 + [w.DWORD] * 8 + [w.LPCWSTR]),
            "SelectObject": (h, [h, h]),
            "DeleteObject": (w.BOOL, [h]),
            "GetStockObject": (h, [ctypes.c_int]),
            "SetBkMode": (ctypes.c_int, [h, ctypes.c_int]),
            "SetTextColor": (w.DWORD, [h, w.DWORD]),
            "Ellipse": (w.BOOL, [h] + [ctypes.c_int] * 4),
        },
        kernel32: {
            "GetCurrentThreadId": (w.DWORD, []),
            "GetModuleHandleW": (h, [w.LPCWSTR]),
        },
    }
    for dll, functions in signatures.items():
        for name, (restype, argtypes) in functions.items():
            fn = getattr(dll, name)
            fn.restype, fn.argtypes = restype, argtypes
    return user32, gdi32, kernel32


def _per_monitor_dpi(user32):
    """Make this thread see physical pixels, like FFmpeg does. Returns the previous context."""
    try:
        fn = user32.SetThreadDpiAwarenessContext
    except AttributeError:
        return None
    fn.restype, fn.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    return fn(ctypes.c_void_p(-4))


def list_monitors():
    """Monitors in DXGI output order (the primary one is output 0), with physical pixel rectangles."""
    if sys.platform != "win32":
        return []
    from ctypes import wintypes as w

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD),
                    ("szDevice", w.WCHAR * 32)]

    user32 = _libs()[0]
    previous = _per_monitor_dpi(user32)
    found = []
    proc_type = ctypes.WINFUNCTYPE(w.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, w.LPARAM)

    def collect(handle, _dc, _rect, _data):
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            r = info.rcMonitor
            found.append({"device": info.szDevice, "x": r.left, "y": r.top, "width": r.right - r.left,
                          "height": r.bottom - r.top, "primary": bool(info.dwFlags & 1)})
        return True

    callback = proc_type(collect)
    try:
        user32.EnumDisplayMonitors(None, None, callback, 0)
    finally:
        if previous:
            user32.SetThreadDpiAwarenessContext(previous)
    found.sort(key=lambda m: (not m["primary"], m["device"]))
    return [{"index": i, "name": f"Pantalla {i + 1}", **m} for i, m in enumerate(found)]


# ---------------- global hotkey ----------------
class HotkeyListener:
    """RegisterHotKey belongs to the thread that called it, so one thread owns it and runs its message loop."""

    def __init__(self, callback):
        self.callback = callback
        self.ok, self.error = False, None
        self._request = None
        self._applied = threading.Event()
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="clipforge-hotkey", daemon=True)
        self._thread_id = None
        self._thread.start()
        self._ready.wait(2)

    def set(self, text):
        """Register `text` in place of the previous shortcut. Returns (ok, error)."""
        with self._lock:
            try:
                self._request = parse_hotkey(text)
            except ValueError as e:
                self.ok, self.error = False, str(e)
                return self.ok, self.error
            self._applied.clear()
            self._user32.PostThreadMessageW(self._thread_id, _WM_SET_HOTKEY, 0, 0)
            if not self._applied.wait(2):
                self.ok, self.error = False, "No se pudo registrar el atajo."
            return self.ok, self.error

    def stop(self):
        if self._thread.is_alive():
            self._user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
            self._thread.join(timeout=2)

    def _run(self):
        from ctypes import wintypes as w

        user32, _, kernel32 = _libs()
        self._user32 = user32
        msg = w.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)   # creates this thread's message queue
        self._thread_id = kernel32.GetCurrentThreadId()
        self._ready.set()
        registered = False
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_HOTKEY:
                    self.callback()
                elif msg.message == _WM_SET_HOTKEY:
                    if registered:
                        user32.UnregisterHotKey(None, 1)
                    mods, vk, _text = self._request
                    registered = bool(user32.RegisterHotKey(None, 1, mods | _MOD_NOREPEAT, vk))
                    code = 0 if registered else ctypes.get_last_error()
                    self.ok = registered
                    self.error = None if registered else (
                        "Ese atajo ya lo usa otra aplicación." if code == 1409
                        else f"No se pudo registrar el atajo (error {code} de Windows).")
                    self._applied.set()
        finally:
            if registered:
                user32.UnregisterHotKey(None, 1)


# ---------------- REC overlay ----------------
_overlay_windows = {}   # hwnd -> Indicator
_overlay_proc = None    # the window procedure must outlive every window of the class
_overlay_lock = threading.Lock()


def _register_overlay_class(user32, kernel32):
    global _overlay_proc
    from ctypes import wintypes as w

    proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, w.UINT, w.WPARAM, w.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", w.UINT), ("lpfnWndProc", proc_type), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p),
                    ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
                    ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR)]

    with _overlay_lock:
        if _overlay_proc:
            return

        def window_proc(hwnd, message, wparam, lparam):
            indicator = _overlay_windows.get(hwnd)
            if indicator and indicator._handle(hwnd, message, wparam):
                return 0
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)

        proc = proc_type(window_proc)
        cls = WNDCLASSW(lpfnWndProc=proc, hInstance=kernel32.GetModuleHandleW(None), lpszClassName=OVERLAY_CLASS)
        user32.RegisterClassW(ctypes.byref(cls))
        _overlay_proc = proc


class Indicator:
    """Topmost, click-through, non-activating "REC mm:ss" box, excluded from screen capture."""

    _SAVING, _SAVED, _FAILED = _WM_APP + 2, _WM_APP + 3, _WM_APP + 4

    def __init__(self, monitor):
        self.monitor = monitor
        self.text = None            # None: show the running clock
        self.excluded = False
        self.hwnd = None
        self._started = time.monotonic()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="clipforge-overlay", daemon=True)
        self._thread.start()
        self._ready.wait(2)

    def saving(self):
        self._post(self._SAVING)

    def saved(self):
        self._post(self._SAVED)

    def failed(self):
        self._post(self._FAILED)

    def close(self):
        self._post(_WM_CLOSE)
        self._thread.join(timeout=2)

    def _post(self, message):
        if self.hwnd:
            self._user32.PostMessageW(self.hwnd, message, 0, 0)

    def _run(self):
        from ctypes import wintypes as w

        try:
            user32, gdi32, kernel32 = _libs()
            self._user32, self._gdi32 = user32, gdi32
            _per_monitor_dpi(user32)
            _register_overlay_class(user32, kernel32)
            self.scale = max(1.0, self.monitor["height"] / 1080)
            width, height, margin = (int(v * self.scale) for v in (170, 40, 16))
            x = self.monitor["x"] + self.monitor["width"] - width - margin
            y = self.monitor["y"] + margin
            # TOPMOST | LAYERED | TRANSPARENT | NOACTIVATE | TOOLWINDOW, WS_POPUP
            hwnd = user32.CreateWindowExW(0x8 | 0x80000 | 0x20 | 0x08000000 | 0x80, OVERLAY_CLASS, "ClipForge REC",
                                          0x80000000, x, y, width, height, None, None,
                                          kernel32.GetModuleHandleW(None), None)
            if not hwnd:
                return
            _overlay_windows[hwnd] = self
            self.hwnd = hwnd
            radius = int(14 * self.scale)
            user32.SetWindowRgn(hwnd, gdi32.CreateRoundRectRgn(0, 0, width + 1, height + 1, radius, radius), True)
            user32.SetLayeredWindowAttributes(hwnd, 0, 225, 0x2)
            self.excluded = bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))   # WDA_EXCLUDEFROMCAPTURE
            user32.ShowWindow(hwnd, 4)          # SW_SHOWNOACTIVATE
            user32.UpdateWindow(hwnd)
            user32.SetTimer(hwnd, 1, 250, None)
            self._ready.set()
            msg = w.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            _overlay_windows.pop(hwnd, None)
        finally:
            self._ready.set()

    def _handle(self, hwnd, message, wparam):
        user32 = self._user32
        if message == _WM_PAINT:
            self._paint(hwnd)
        elif message == _WM_TIMER and wparam == 2:
            user32.DestroyWindow(hwnd)
        elif message == _WM_TIMER:
            user32.InvalidateRect(hwnd, None, True)
        elif message in (self._SAVING, self._SAVED, self._FAILED):
            self.text = {self._SAVING: "Guardando…", self._SAVED: "Guardado ✓", self._FAILED: "No se guardó"}[message]
            user32.KillTimer(hwnd, 1)
            if message != self._SAVING:
                user32.SetTimer(hwnd, 2, 2000, None)
            user32.InvalidateRect(hwnd, None, True)
        elif message == _WM_CLOSE:
            user32.DestroyWindow(hwnd)
        elif message == _WM_DESTROY:
            user32.PostQuitMessage(0)
        else:
            return False
        return True

    def _paint(self, hwnd):
        from ctypes import wintypes as w

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [("hdc", ctypes.c_void_p), ("fErase", w.BOOL), ("rcPaint", w.RECT), ("fRestore", w.BOOL),
                        ("fIncUpdate", w.BOOL), ("rgbReserved", w.BYTE * 32)]

        user32, gdi32 = self._user32, self._gdi32
        paint, rect = PAINTSTRUCT(), w.RECT()
        dc = user32.BeginPaint(hwnd, ctypes.byref(paint))
        user32.GetClientRect(hwnd, ctypes.byref(rect))
        background = gdi32.CreateSolidBrush(0x00201A18)    # COLORREF is 0x00BBGGRR
        user32.FillRect(dc, ctypes.byref(rect), background)
        gdi32.DeleteObject(background)
        text = self.text
        if text is None:
            seconds = int(time.monotonic() - self._started)
            text = f"REC {seconds // 60:02d}:{seconds % 60:02d}"
            red = gdi32.CreateSolidBrush(0x003030E8)
            old_brush = gdi32.SelectObject(dc, red)
            old_pen = gdi32.SelectObject(dc, gdi32.GetStockObject(8))    # NULL_PEN
            size = int(14 * self.scale)
            left, top = int(18 * self.scale), (rect.bottom - size) // 2
            gdi32.Ellipse(dc, left, top, left + size + 1, top + size + 1)
            gdi32.SelectObject(dc, old_brush)
            gdi32.SelectObject(dc, old_pen)
            gdi32.DeleteObject(red)
            rect.left = int(28 * self.scale)
        font = gdi32.CreateFontW(-int(19 * self.scale), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
        old_font = gdi32.SelectObject(dc, font)
        gdi32.SetBkMode(dc, 1)
        gdi32.SetTextColor(dc, 0x00FFFFFF)
        user32.DrawTextW(dc, text, -1, ctypes.byref(rect), 0x1 | 0x4 | 0x20)    # centered, single line
        gdi32.SelectObject(dc, old_font)
        gdi32.DeleteObject(font)
        user32.EndPaint(hwnd, ctypes.byref(paint))


# ---------------- tones ----------------
def _write_tone(path, notes, rate=44100):
    frames = bytearray()
    for frequency in notes:
        count = int(rate * 0.09)
        for i in range(count):
            envelope = min(1.0, i / 300, (count - i) / 300)
            frames += struct.pack("<h", int(9000 * envelope * math.sin(2 * math.pi * frequency * i / rate)))
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(bytes(frames))


def play_tone(kind, folder):
    """kind: "start" (rising) or "stop" (falling)."""
    if sys.platform != "win32":
        return
    import winsound

    path = Path(folder) / f"record-{kind}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_tone(path, (660, 990) if kind == "start" else (990, 660))
    winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
