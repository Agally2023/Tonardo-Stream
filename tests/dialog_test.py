"""Windows only: a download from the extension must open the download window in the packaged app."""
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab

APP = "http://127.0.0.1:8798"


def titles():
    user32, found = ctypes.windll.user32, []

    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            text = ctypes.create_unicode_buffer(200)
            user32.GetWindowTextW(hwnd, text, 200)
            found.append(text.value)
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
    return found


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
    (Path(home) / "Downloads").mkdir()
    env = dict(os.environ, PORT="8798", HOME=home, USERPROFILE=home)
    env.pop("NO_BROWSER", None)
    app = subprocess.Popen([sys.argv[1], "--background"], env=env)
    try:
        time.sleep(12)
        body = json.dumps({"url": "http://127.0.0.1:9/movie.mp4", "quality": "best", "fallbacks": []}).encode()
        request = urllib.request.Request(APP + "/download", body, {"Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=20)
        time.sleep(12)
        ImageGrab.grab().save("dialog.png")
        print(titles())
        assert "Tornado Stream download" in titles(), "the download window did not open"
        print("Download window test passed")
    finally:
        app.kill()
        app.wait()
