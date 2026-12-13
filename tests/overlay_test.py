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

            class App:
                def start(self, url, quality):
                    return {"message": "test", "done": True}

                open_page = open_folder = quit = lambda self: None

            rect = overlay.window_rect(hwnd)
            shots = []
            for _ in range(3):
                shots.append(ImageGrab.grab(rect, all_screens=True))
                time.sleep(0.6)
            print("window", rect, "url", overlay.read_url(hwnd),
                  "motion", [overlay.find_motion(a, b) for a, b in zip(shots, shots[1:])], flush=True)
            import uiautomation as auto

            def show(control, depth):
                if control.ControlTypeName == "EditControl":
                    print("edit:", depth, control.Name, repr(control.GetValuePattern().Value), flush=True)
                if depth < 16 and control.ControlTypeName != "DocumentControl":
                    for child in control.GetChildren():
                        show(child, depth + 1)

            show(auto.ControlFromHandle(hwnd), 0)
            button = overlay.Button(App())
            result = {}

            def check():
                target = button.watcher.target
                result["target"] = target
                w = button.watcher
                print("watcher", w.hwnd, w.url, w.box, w.seen, flush=True)
                if target:
                    result["button"] = (button.root.winfo_rootx(), button.root.winfo_rooty(),
                                        button.root.winfo_width())
                ImageGrab.grab().save("overlay.png")
                button.root.destroy()

            button.root.after(12000, check)
            button.run()
            print("front window:", overlay.process_name(ctypes.windll.user32.GetForegroundWindow()))
            print(result)
            url, box = result["target"]
            assert url.endswith("/watch.html"), url
            width, height = box[2] - box[0], box[3] - box[1]
            assert 450 < width < 1100 and 250 < height < 620, f"box is not the video: {box}"
            x, y, w = result["button"]
            assert abs((x + w) - box[2]) < 20 and abs(y - box[1]) < 20, "button is not on the video's corner"
            print("Floating button test passed")
        finally:
            browser.kill()
            server.shutdown()


if __name__ == "__main__":
    main()
