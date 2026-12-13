"""Windows: a green honeycomb that floats over the video in your browser. No extension needed.

The video is found by watching the browser window for movement, and the page's
address is read from the address bar through Windows accessibility.
"""
import ctypes
import os
import re
import threading
import time
import tkinter as tk
import uuid
import webbrowser
from ctypes import wintypes
from urllib.parse import urlparse

from PIL import ImageChops, ImageDraw, ImageFilter, ImageGrab, ImageTk, Image

BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
VIDEO_PAGE = re.compile(
    r"youtube\.com/(watch|shorts|live)|youtu\.be/|vimeo\.com/\d|dailymotion\.com/video|"
    r"tiktok\.com/.+/video|instagram\.com/(reel|p)/|facebook\.com/.*(watch|videos|reel)|"
    r"(twitter|x)\.com/.+/status|reddit\.com/r/.+/comments|twitch\.tv/|\.(mp4|webm|m3u8)(\?|$)", re.I)
QUALITIES = [("best", "Best quality"), ("1080", "Up to 1080p"), ("720", "Up to 720p"),
             ("480", "Up to 480p"), ("audio", "Audio only (MP3)")]
CELL = 8  # movement is measured on a picture shrunk this many times
KEY = "#ff00fe"  # drawn pixels of this colour are see-through


def find_motion(before, after):
    """Return the box (left, top, right, bottom) of the largest moving area, or None."""
    if before.size != after.size:
        return None
    size = (max(1, before.width // CELL), max(1, before.height // CELL))
    a, b = (i.convert("L").resize(size, Image.BOX) for i in (before, after))
    # Thicken the changes so that parts of one picture join up.
    mask = ImageChops.difference(a, b).point(lambda v: 255 if v > 10 else 0).filter(ImageFilter.MaxFilter(5))
    width, height = mask.size
    cells = bytearray(mask.tobytes())
    best, best_area = None, 0
    for start in range(len(cells)):
        if not cells[start]:
            continue
        cells[start] = 0
        stack = [start]
        left, top, right, bottom = width, height, 0, 0
        while stack:
            i = stack.pop()
            x, y = i % width, i // width
            left, top, right, bottom = min(left, x), min(top, y), max(right, x), max(bottom, y)
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < width and 0 <= ny < height and cells[ny * width + nx]:
                    cells[ny * width + nx] = 0
                    stack.append(ny * width + nx)
        # Undo the thickening.
        box = ((left + 2) * CELL, (top + 2) * CELL, (right - 1) * CELL, (bottom - 1) * CELL)
        w, h = box[2] - box[0], box[3] - box[1]
        if w >= 200 and h >= 120 and w * h > best_area:
            best, best_area = box, w * h
    return best


def as_link(text):
    """Turn what the address bar shows into a web link, or None."""
    text = (text or "").strip()
    if not text or " " in text:
        return None
    if "://" not in text:
        # The address bar hides the start. Local addresses are usually plain http.
        local = re.match(r"(localhost|\d+\.\d+\.\d+\.\d+)(?=[:/]|$)", text)
        text = ("http://" if local else "https://") + text
    parts = urlparse(text)
    host = parts.hostname or ""
    return text if parts.scheme in ("http", "https") and ("." in host or host == "localhost") else None


def process_name(hwnd):
    kernel32, user32 = ctypes.windll.kernel32, ctypes.windll.user32
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return ""
    buffer, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    ok = kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return os.path.basename(buffer.value).lower() if ok else ""


def window_rect(hwnd):
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def read_url(hwnd):
    """Read the address bar. The web page itself is never searched."""
    import uiautomation as auto
    queue = [(auto.ControlFromHandle(hwnd), 0)]
    seen = 0
    while queue and seen < 400:
        control, depth = queue.pop(0)
        seen += 1
        kind = control.ControlTypeName
        if kind == "DocumentControl":
            continue
        if kind == "EditControl":
            link = as_link(control.GetValuePattern().Value)
            if link:
                return link
        if depth < 14:
            queue.extend((child, depth + 1) for child in control.GetChildren())
    return None


class Watcher(threading.Thread):
    """Looks at the browser in front and notes where the video is."""

    def __init__(self):
        super().__init__(daemon=True)
        self.target = None  # (link, box on screen) or None
        self.paused = False
        self.hwnd = None
        self.url = self.box = self.seen = self.frame = None

    def run(self):
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            while True:
                try:
                    if not self.paused:
                        self.look()
                except Exception as e:  # a window can close while it is being read
                    print("overlay:", e, flush=True)
                time.sleep(0.6)

    def look(self):
        user32 = ctypes.windll.user32
        front = user32.GetForegroundWindow()
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(front, ctypes.byref(owner))
        if owner.value == os.getpid():
            pass  # the button itself was clicked
        elif process_name(front) in BROWSERS:
            self.hwnd = front
        elif front:
            self.target = self.frame = None
            return
        if not self.hwnd or user32.IsIconic(self.hwnd):
            self.target = None
            return
        url = read_url(self.hwnd) or self.url  # full screen hides the address bar
        if url != self.url:
            self.url, self.box, self.seen, self.frame = url, None, None, None
        left, top, right, bottom = window_rect(self.hwnd)
        scale = user32.GetDpiForWindow(self.hwnd) / 96
        area = (left + 8, top + int(90 * scale), right - 8, bottom - 8)  # skip the toolbars
        if area[2] - area[0] < 250 or area[3] - area[1] < 150:
            self.target = None
            return
        frame = ImageGrab.grab(area, all_screens=True)
        moving = find_motion(self.frame, frame) if self.frame else None
        self.frame = frame
        if moving:
            moving = (moving[0] + area[0], moving[1] + area[1], moving[2] + area[0], moving[3] + area[1])
            # Two looks in a row must agree, so that scrolling does not move the button.
            if self.seen and overlap(self.seen, moving):
                # Keep the larger box while only part of the picture is moving.
                if not (self.box and inside(moving, self.box)):
                    self.box = moving
        self.seen = moving
        if url and self.box:
            self.target = (url, self.box)
        elif url and VIDEO_PAGE.search(url):
            # A paused video does not move; still offer the button on video pages.
            self.target = (url, area)
        else:
            self.target = None


def overlap(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def inside(a, b):
    return a[0] >= b[0] - CELL * 2 and a[1] >= b[1] - CELL * 2 and a[2] <= b[2] + CELL * 2 and a[3] <= b[3] + CELL * 2


def honeycomb(size):
    from packaging_icons import shapes
    k = 4
    picture = Image.new("RGBA", (size * k, size * k))
    draw = ImageDraw.Draw(picture)
    for points, colour in shapes():
        draw.polygon([(x * size * k / 48, y * size * k / 48) for x, y in points], fill=colour)
    picture = picture.resize((size, size), Image.LANCZOS)
    # See-through windows cannot blend edges, so make each pixel solid or empty.
    solid = Image.new("RGB", picture.size, KEY)
    solid.paste(picture.convert("RGB"), mask=picture.getchannel("A").point(lambda v: 255 if v > 127 else 0))
    return solid


class Button:
    def __init__(self, app):
        """app supplies start(url, quality) -> job, open_page(), open_folder() and quit()."""
        self.app = app
        self.job = None
        self.shown = None
        self.hide_note = None
        self.watcher = Watcher()
        self.previous = ctypes.windll.user32.GetForegroundWindow()
        self.root = root = tk.Tk()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-transparentcolor", KEY)
        root.configure(bg=KEY)
        self.size = root.winfo_fpixels("1i") / 96 * 48
        self.picture = ImageTk.PhotoImage(honeycomb(int(self.size)))
        icon = tk.Label(root, image=self.picture, bg=KEY, cursor="hand2")
        icon.pack(anchor="e")
        icon.bind("<Button-1>", lambda e: self.toggle())
        icon.bind("<Button-3>", lambda e: self.toggle())
        self.note = tk.Label(root, bg="#111111", fg="white", padx=8, pady=4, wraplength=260)
        self.menu = tk.Frame(root, bg="#111111", highlightthickness=1, highlightbackground="#16a34a")
        for value, label in QUALITIES:
            self.item(label, lambda v=value: self.download(v))
        self.item("Open Tornado Stream page", app.open_page)
        self.item("Open downloads folder", app.open_folder)
        self.item("Exit Tornado Stream", app.quit)
        root.update_idletasks()
        self.keep_focus_in_browser()

    def keep_focus_in_browser(self):
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80)

    def item(self, label, action):
        row = tk.Label(self.menu, text=label, bg="#111111", fg="white", anchor="w", padx=14, pady=6, cursor="hand2")
        row.pack(fill="x")
        row.bind("<Enter>", lambda e: row.configure(bg="#166534"))
        row.bind("<Leave>", lambda e: row.configure(bg="#111111"))
        row.bind("<Button-1>", lambda e: (self.close_menu(), action()))

    def toggle(self):
        if self.menu.winfo_ismapped():
            self.close_menu()
        else:
            self.watcher.paused = True  # the menu must not count as movement or move away
            self.menu.pack(anchor="e")

    def close_menu(self):
        self.menu.pack_forget()
        self.watcher.frame = None
        self.watcher.paused = False

    def download(self, quality):
        if not self.shown:
            return self.say("Open a video in your browser first.", 4)
        self.job = self.app.start(self.shown[0], quality)

    def say(self, text, seconds=0):
        self.note.configure(text=text)
        self.note.pack(anchor="e", after=self.root.winfo_children()[0])
        if self.hide_note:
            self.root.after_cancel(self.hide_note)
        self.hide_note = self.root.after(int(seconds * 1000), self.note.pack_forget) if seconds else None

    def place(self, right, top):
        self.root.update_idletasks()
        width = self.root.winfo_reqwidth()
        self.root.geometry(f"+{int(right - width)}+{int(top)}")

    def tick(self):
        busy = self.menu.winfo_ismapped() or self.job is not None
        target = self.watcher.target
        if not self.menu.winfo_ismapped():
            self.shown = target
        if self.job is not None:
            done = self.job["done"]
            self.say(self.job["message"][:200], 8 if done else 0)
            if done:
                self.job = None
        if self.shown:
            box = self.shown[1]
            self.place(box[2] - 8, box[1] + 8)
        elif not busy and time.time() > self.hello:
            # Moved off screen, not hidden: showing a window again can take the keyboard.
            self.root.geometry("+-32000+-32000")
        self.root.after(300, self.tick)

    def run(self):
        # Show where the button lives for a few seconds, so it is clear the app has started.
        self.hello = time.time() + 6
        self.say("Tornado Stream is running. Play a video in your browser.", 6)
        self.place(self.root.winfo_screenwidth() - 24, self.root.winfo_screenheight() - 200)
        # A new window takes the keyboard once. Hand it back to the program in use.
        self.root.after(200, lambda: ctypes.windll.user32.SetForegroundWindow(self.previous))
        self.watcher.start()
        self.root.after(300, self.tick)
        self.root.mainloop()


def make_dpi_aware():
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # so positions match the screen's pixels


def start_job(run, jobs, url, quality):
    job = jobs[uuid.uuid4().hex] = {"title": "", "percent": 0, "message": "Starting...", "done": False}
    threading.Thread(target=run, args=(url, quality, job, {}, ""), daemon=True).start()
    return job
