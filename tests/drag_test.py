"""Loads the extension in Chromium and checks that the floating button can be dragged,
that a drag does not open the menu, and that the new place is kept."""
import http.server
import pathlib
import sys
import tempfile
import threading
import time

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGE = b"<html><body style='margin:0'><video id=v style='position:absolute;left:100px;top:80px;width:640px;height:360px;background:#333'></video></body></html>"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}/"


def box(page):
    return page.evaluate("""() => { const r = document.getElementById('tornado-stream').getBoundingClientRect();
        return {x: r.x, y: r.y, w: r.width, h: r.height, display: getComputedStyle(document.getElementById('tornado-stream')).display}; }""")


def wait_shown(page):
    for _ in range(40):
        try:
            if box(page)["display"] == "block":
                return box(page)
        except Exception:
            pass
        time.sleep(0.25)
    sys.exit("the button never appeared")


def fail(text):
    sys.exit("FAILED: " + text)


with tempfile.TemporaryDirectory() as profile, sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        profile, channel="chromium", headless=True,
        args=[f"--disable-extensions-except={ROOT / 'extension'}", f"--load-extension={ROOT / 'extension'}"])
    page = ctx.new_page()
    page.set_viewport_size({"width": 1000, "height": 700})
    page.goto(URL)
    first = wait_shown(page)
    print("start", first)
    if abs(first["x"] + first["w"] - (100 + 640 - 8)) > 3 or abs(first["y"] - 88) > 3:
        fail("the button does not start at the video's top right")

    # Drag it to the lower left of the video.
    cx, cy = first["x"] + first["w"] / 2, first["y"] + 22
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx - 200, cy + 100, steps=8)
    page.mouse.move(cx - 400, cy + 200, steps=8)
    page.mouse.up()
    time.sleep(0.8)  # the 500 ms timer must not pull it back
    moved = box(page)
    print("moved", moved)
    if abs((moved["x"] - first["x"]) + 400) > 4 or abs((moved["y"] - first["y"]) - 200) > 4:
        fail("the button did not follow the mouse")
    if moved["h"] > 80:
        fail("a drag opened the menu")

    # A plain click still opens the menu.
    page.mouse.click(moved["x"] + moved["w"] / 2, moved["y"] + 22)
    time.sleep(0.3)
    if box(page)["h"] < 150:
        fail("a click no longer opens the menu")
    page.mouse.click(950, 100)  # click on an empty part of the page closes it
    time.sleep(0.3)

    # It keeps its place on the video when the video is resized.
    page.evaluate("document.getElementById('v').style.width='320px'")
    smaller = None
    for _ in range(20):  # a slow computer may take a moment to notice
        time.sleep(0.5)
        smaller = box(page)
        if smaller["display"] == "block":
            break
    print("after resize", smaller)
    if smaller["display"] != "block":
        print(page.evaluate("""() => { const v = document.getElementById('v'), r = v.getBoundingClientRect();
            return {rect: [r.x, r.y, r.width, r.height], visibility: getComputedStyle(v).visibility,
            full: String(document.fullscreenElement), inner: [innerWidth, innerHeight]}; }"""))
    if not (100 <= smaller["x"] <= 100 + 320):
        fail("the button left the video when it shrank")

    # A new visit finds it where it was left.
    page.evaluate("document.getElementById('v').style.width='640px'")
    time.sleep(0.8)
    page.reload()
    again = wait_shown(page)
    time.sleep(0.8)
    again = box(page)
    print("after reload", again)
    if abs(again["x"] - moved["x"]) > 6 or abs(again["y"] - moved["y"]) > 6:
        fail("the place was not remembered")

    # It cannot be dragged out of the window.
    page.mouse.move(again["x"] + 20, again["y"] + 22)
    page.mouse.down()
    page.mouse.move(-500, 5000, steps=10)
    page.mouse.up()
    time.sleep(0.8)
    edge = box(page)
    print("edge", edge)
    if edge["x"] < -1 or edge["y"] + edge["h"] > 701:
        fail("the button went outside the window")
    ctx.close()
print("drag test passed")
