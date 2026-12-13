"""Windows only: the packaged .exe must float over a browser video and save it when clicked."""
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from overlay_test import Quiet, browser_window, overlay  # noqa: E402
from PIL import ImageGrab  # noqa: E402

user32 = ctypes.windll.user32


def button_window(pid):
    """The rectangle of the app's on-screen button."""
    found = []

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            left, top, right, bottom = overlay.window_rect(hwnd)
            if right > left > -10000 and bottom > top:
                found.append((left, top, right, bottom))
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
    return found[0] if found else None


def click(x, y):
    user32.SetCursorPos(int(x), int(y))
    user32.mouse_event(2, 0, 0, 0, 0)
    user32.mouse_event(4, 0, 0, 0, 0)


def main():
    overlay.make_dpi_aware()
    chrome = Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        site, home = Path(tmp) / "site", Path(tmp) / "home"
        site.mkdir()
        (home / "Downloads").mkdir(parents=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25",
                        "-vf", "eq=brightness=0.3*sin(2*PI*t*1.3):eval=frame", "-t", "60",
                        "-pix_fmt", "yuv420p", str(site / "sample.mp4")], check=True)
        (site / "watch.html").write_text(
            "<title>Test</title><body style='margin:60px'><video src='sample.mp4' width=640 height=360 "
            "autoplay muted loop></video>")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()

        env = dict(os.environ, PORT="8798", HOME=str(home), USERPROFILE=str(home))
        env.pop("NO_OVERLAY", None)
        app = subprocess.Popen([sys.argv[1]], env=env)
        browser = None
        try:
            time.sleep(10)
            browser = subprocess.Popen([
                str(chrome), f"--user-data-dir={Path(tmp) / 'profile'}", "--no-first-run",
                "--no-default-browser-check", "--start-maximized",
                "--autoplay-policy=no-user-gesture-required",
                f"http://127.0.0.1:{server.server_port}/watch.html"])
            time.sleep(10)
            user32.SetForegroundWindow(browser_window())
            time.sleep(8)
            assert app.poll() is None, "the app stopped"
            rect = button_window(app.pid)
            print("button", rect, flush=True)
            assert rect, "the floating button is not on screen"
            left, top, right, bottom = rect
            assert 600 < right < 760 and 120 < top < 220, f"the button is not on the video: {rect}"
            click((left + right) / 2, (top + bottom) / 2)
            time.sleep(2)
            left, top, right, bottom = button_window(app.pid)
            ImageGrab.grab().save("overlay.png")
            assert bottom - top > 200, "the menu did not open"
            click(left + 40, top + 48 + 18)  # "Best quality", just under the icon
            saved = home / "Downloads" / "TornadoStream"
            for _ in range(60):
                files = [p.name for p in saved.glob("*.mp4")]
                if files:
                    break
                time.sleep(1)
            print("saved", files)
            assert files, "nothing was saved"
            print("Packaged app test passed")
        finally:
            log = home / ".tornado_stream.log"
            if log.exists():
                print(log.read_text(errors="replace"))
            app.kill()
            app.wait()
            if browser:
                browser.kill()
            server.shutdown()


if __name__ == "__main__":
    main()
