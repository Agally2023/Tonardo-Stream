"""Windows only: opens a browser with a playing video and checks the button's senses."""
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import overlay  # noqa: E402
from PIL import ImageGrab  # noqa: E402


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def browser_window():
    user32, found = ctypes.windll.user32, []

    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd) and overlay.process_name(hwnd) == "chrome.exe":
            left, top, right, bottom = overlay.window_rect(hwnd)
            if right - left > 600 and bottom - top > 400:
                found.append(hwnd)
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
    return found[0] if found else None


def main():
    overlay.make_dpi_aware()
    chrome = Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        site = Path(tmp) / "site"
        site.mkdir()
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25",
                        "-vf", "eq=brightness=0.3*sin(2*PI*t*1.3):eval=frame",
                        "-t", "60", "-pix_fmt", "yuv420p", str(site / "sample.mp4")], check=True)
        (site / "watch.html").write_text(
            "<title>Test</title><body style='margin:60px'><video src='sample.mp4' width=640 height=360 "
            "autoplay muted loop></video>")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        page = f"http://127.0.0.1:{server.server_port}/watch.html"
        browser = subprocess.Popen([str(chrome), f"--user-data-dir={Path(tmp) / 'profile'}", "--no-first-run",
                                    "--no-default-browser-check", "--start-maximized",
                                    "--autoplay-policy=no-user-gesture-required", page])
        try:
            time.sleep(10)
            hwnd = browser_window()
            assert hwnd, "no browser window"
            ctypes.windll.user32.SetForegroundWindow(hwnd)

            user32 = ctypes.windll.user32
            started, result = [], {}

            class App:
                def start(self, url, quality):
                    started.append((url, quality))
                    return {"message": "Saved (test)", "done": True}

                open_page = open_folder = quit = lambda self: None

            button = overlay.Button(App())
            root = button.root

            def click(x, y):
                user32.SetCursorPos(int(x), int(y))
                user32.mouse_event(2, 0, 0, 0, 0)  # left button down
                user32.mouse_event(4, 0, 0, 0, 0)  # and up

            def check():
                w = button.watcher
                print("watcher", w.hwnd, w.url, w.box, "target", w.target, flush=True)
                result["target"] = w.target
                if not w.target:
                    return root.destroy()
                result["button"] = (root.winfo_rootx(), root.winfo_rooty(), root.winfo_width())
                click(root.winfo_rootx() + root.winfo_width() - button.size / 2,
                      root.winfo_rooty() + button.size / 2)
                root.after(1500, choose)

            def choose():
                result["menu"] = bool(button.menu.winfo_ismapped())
                result["focus"] = overlay.process_name(user32.GetForegroundWindow())
                ImageGrab.grab().save("overlay.png")
                if result["menu"]:
                    best = button.menu.winfo_children()[0]
                    click(best.winfo_rootx() + 20, best.winfo_rooty() + best.winfo_height() / 2)
                root.after(1500, root.destroy)

            root.after(12000, check)
            button.run()
            print(result, started)
            assert result["target"], "the video was not found"
            url, box = result["target"]
            assert url == page, url
            width, height = box[2] - box[0], box[3] - box[1]
            assert 450 < width < 1100 and 250 < height < 620, f"box is not the video: {box}"
            x, y, w = result["button"]
            assert abs((x + w) - box[2]) < 20 and abs(y - box[1]) < 20, "button is not on the video's corner"
            assert result["menu"], "the menu did not open"
            assert result["focus"] == "chrome.exe", "the button took the keyboard from the browser"
            assert started == [(page, "best")], started
            print("Floating button test passed")
        finally:
            browser.kill()
            server.shutdown()


if __name__ == "__main__":
    main()
