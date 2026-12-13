"""Windows only: the packaged .exe must start and show the floating button."""
import ctypes
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path


def windows_of(pid):
    user32, found = ctypes.windll.user32, []

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
    return found


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
    (Path(home) / "Downloads").mkdir()
    env = dict(os.environ, PORT="8798", HOME=home, USERPROFILE=home)
    env.pop("NO_OVERLAY", None)
    app = subprocess.Popen([sys.argv[1]], env=env)
    try:
        time.sleep(15)
        assert app.poll() is None, "the app stopped"
        windows = windows_of(app.pid)
        log = Path(home) / ".tornado_stream.log"
        text = log.read_text(errors="replace") if log.exists() else ""
        print(text)
        assert windows, "no floating button window"
        assert "Traceback" not in text and "Exception" not in text, "the app reported an error"
        print("Packaged app test passed")
    finally:
        app.kill()
        app.wait()
