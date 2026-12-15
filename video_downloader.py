#!/usr/bin/env python3
"""Tornado Stream: a local web page on top of yt-dlp.

Setup:  pip install -U "yt-dlp[default]"   (also install ffmpeg and Deno)
Turbo:  install aria2 to download files over several connections at once.
Run:    python video_downloader.py
Only download content you own or have permission to save.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

# Each download remembers the programs it starts, so that Cancel can stop them.
CURRENT = threading.local()


class TrackedPopen(subprocess.Popen):
    def __init__(self, *args, **kwargs):
        if os.name == "nt":  # no console windows flashing up
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        super().__init__(*args, **kwargs)
        job = getattr(CURRENT, "job", None)
        if job is not None:
            job["_procs"].append(self)


subprocess.Popen = TrackedPopen  # must happen before yt-dlp is imported

try:
    import yt_dlp
except ImportError:
    raise SystemExit('yt-dlp is missing. Run: pip install -U "yt-dlp[default]"')

import choices
import cloud
import convert
import dialog
import library
import sizing
import window
import updater

HOST, PORT = "127.0.0.1", int(os.environ.get("PORT", 8765))
ANDROID = Path.home() / "storage" / "downloads"   # Termux
BASE = ANDROID if ANDROID.exists() else Path.home() / "Downloads"
OUT = BASE / "TornadoStream"
# The Windows build ships ffmpeg, Deno and aria2 in a "bin" folder beside the .exe.
APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
os.environ["PATH"] = str(APP_DIR / "bin") + os.pathsep + os.environ.get("PATH", "")
FFMPEG = shutil.which("ffmpeg") is not None
ARIA2 = shutil.which("aria2c") is not None
JOBS = {}
DIALOGS = {}
UPDATE = {"message": ""}
WINDOW = None
QUITTING = False
EXTENSION_SEEN = 0

try:
    import curl_cffi  # noqa: F401  (lets yt-dlp connect the way Chrome does)
    from yt_dlp.networking.impersonate import ImpersonateTarget
    IMPERSONATE = True
except ImportError:
    IMPERSONATE = False

def clean_title(title):
    """Make a page title safe to use as a file name."""
    title = re.sub(r'[\\/:*?"<>|%\x00-\x1f]+', " ", title)
    return " ".join(title.split()).encode()[:80].decode(errors="ignore").strip(" .")


def extras(data):
    """Optional details the extension sends with a video stream it detected."""
    headers = {}
    for key, name in (("referer", "Referer"), ("origin", "Origin"), ("userAgent", "User-Agent")):
        value = data.get(key)
        if isinstance(value, str) and value.isprintable() and value:
            headers[name] = value[:2000]
    title = data.get("title")
    return headers, clean_title(title) if isinstance(title, str) else ""


def options(headers, cookies, turbo):
    opts = {
        "http_headers": headers,
        "noplaylist": True,
        "playlist_items": "1",
        "quiet": True,
        "noprogress": True,
        "concurrent_fragment_downloads": 8,
        "fixup": "never",  # stage 2 repairs and converts
        "socket_timeout": 30,
        "retries": 20,
        "fragment_retries": 20,
        # Windows may keep a big file busy for a moment (a scanner, a sync program).
        "file_access_retries": 30,
    }
    if cookies:
        opts["cookiefile"] = str(cookies)
    if turbo is None:
        opts["impersonate"] = ImpersonateTarget("chrome")
    if turbo:
        # aria2 splits ordinary files across connections, as IDM does.
        opts["external_downloader"] = {"http": "aria2c"}
        # The control file, saved every second, is how progress is measured.
        opts["external_downloader_args"] = {"aria2c": ["-x8", "-s8", "-k1M", "--auto-save-interval=1",
                                                       "--file-allocation=none"]}
    return opts


class LiveVideo(Exception):
    pass


class Cancelled(Exception):
    pass


def fetch(url, quality, job, headers, title, cookies, work, turbo):
    """Stage 1: download the video and audio as they are. Returns (parts, name)."""
    select = dict(options(headers, cookies, turbo),
                  format="bestaudio/best" if quality == "audio" else "bv*+ba/b")
    if quality not in ("best", "audio"):
        height = convert.SMALLER[quality][0] if quality in convert.SMALLER else quality
        select["format_sort"] = [f"res:{height}"]
    with yt_dlp.YoutubeDL(select) as ydl:
        info = ydl.extract_info(url, download=False)
        if "entries" in info:
            info = next(iter(info["entries"]), None)
            if not info:
                raise RuntimeError("No video was found on this page.")
        if info.get("is_live"):
            # Recording a broadcast would run until it ends, with no progress to show.
            raise LiveVideo("This is a live broadcast. Download it after it has ended.")
        chosen = info.get("requested_formats") or [info]
        job["title"] = title or info.get("title") or url
        job["message"] = "Measuring the file size..."
        sizes, exact = sizing.measure(ydl, chosen, info.get("duration"))
    ids = [f["format_id"] for f in chosen]
    job.update(total_bytes=sum(sizes), exact=exact)
    if quality in convert.SMALLER:
        job["final_bytes"] = convert.smaller_size(quality, info.get("duration"), sum(sizes))
    check_space(convert.space_needed(chosen, sum(sizes), quality, job.get("final_bytes", 0)))
    # A bare stream is usually called "master" or "index", so prefer the page title.
    name = (f"{title} [{hashlib.sha1(url.encode()).hexdigest()[:8]}]" if title else
            clean_title(f"{info.get('title') or 'video'}") + f" [{clean_title(str(info.get('id')))[:20]}]")
    part = {"n": 0, "before": 0}
    speed = sizing.Speed()

    def show(got, of_part, cells=""):
        """got and of_part describe the video or audio file now arriving."""
        if not job["exact"]:
            sizes[part["n"]] = int(of_part)
        done = part["before"] + got
        total = max(done, part["before"] + of_part + sum(sizes[part["n"] + 1:]))
        rate, left = speed.update(done, total)
        job.update(done_bytes=int(done), total_bytes=int(total), speed=rate, left=left, parts=cells,
                   download=min(99, done * 100 / total) if total else 0)
        job["message"] = f"Downloading {job['download']:.0f}%"

    def watch_aria2(stop):
        while not stop.wait(0.7):
            for control in work.glob("*.aria2"):
                found = dialog.aria2_progress(control)
                if found and part["n"] < len(ids):
                    show(found[0], found[1], found[2])

    def progress(d):
        if job["_cancel"]:
            raise Cancelled()
        if part["n"] >= len(ids):
            return
        got = d.get("downloaded_bytes") or d.get("total_bytes") or 0
        expected = sizes[part["n"]]
        if d["status"] == "finished":
            got = d.get("total_bytes") or got
            part["before"] += got
            sizes[part["n"]] = got
            part["n"] += 1
            job.update(done_bytes=part["before"], total_bytes=part["before"] + sum(sizes[part["n"]:]))
            return
        fraction = d["fragment_index"] / d["fragment_count"] if d.get("fragment_count") else None
        if d.get("total_bytes"):
            of_part = d["total_bytes"]
        elif fraction is not None and expected:
            # Start from the measurement and lean on what has really arrived as it grows.
            measured = got / fraction if fraction else expected
            of_part = max(got, expected * (1 - fraction) + measured * fraction)
        else:
            of_part = max(got, expected or d.get("total_bytes_estimate") or 0)
        if of_part:
            show(got, of_part)

    get = dict(options(headers, cookies, turbo), format=",".join(ids),
               outtmpl=str(work / "part.%(format_id).40s.%(ext)s"), progress_hooks=[progress])
    stop = threading.Event()
    threading.Thread(target=watch_aria2, args=(stop,), daemon=True).start()
    try:
        with yt_dlp.YoutubeDL(get) as ydl:
            ydl.extract_info(url, download=True)
    finally:
        stop.set()
    parts = sorted(p for p in work.iterdir()
                   if p.name.startswith("part.") and p.suffix not in (".part", ".ytdl", ".aria2"))
    if not parts:
        raise RuntimeError("Nothing was downloaded.")
    return parts, f"{name} {quality}"


class NoSpace(Exception):
    pass


def check_space(needed):
    """A film can be many gigabytes, so say at the start if it will not fit."""
    free = shutil.disk_usage(OUT).free
    if needed and free < needed:
        raise NoSpace(f"Not enough free disk space. This needs about {sizing.readable(needed)} "
                      f"and there is {sizing.readable(free)}. Choose a smaller quality, or free some space.")


def explain(error):
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    if "Unsupported URL" in text:
        return ("This page cannot be read from its link alone. Open it in your browser, play "
                "the video and click the green Tornado Stream button.")
    if "HTTP Error 404" in text or "HTTP Error 403" in text:
        return ("The site refused the video's address. Reload the page, play the video for a "
                "few seconds, then click the green button again.")
    if "DRM" in text:
        return "This video is copy-protected (DRM) and cannot be downloaded."
    return text


def cookie_file(cookies, path):
    """Write the browser's cookies for this video, so the site sees the same session."""
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies[:200]:
        row = [c.get("domain", ""), "TRUE" if str(c.get("domain", "")).startswith(".") else "FALSE",
               c.get("path", "/"), "TRUE" if c.get("secure") else "FALSE",
               str(int(c.get("expirationDate") or 0)), c.get("name", ""), c.get("value", "")]
        if all(isinstance(v, str) and v.isprintable() for v in row):
            lines.append("\t".join(row))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def new_job(url, quality, headers, title, fallbacks, cookies):
    return {"title": title, "page": url, "quality": quality, "streams": len(fallbacks),
            "version": updater.VERSION, "log": [], "download": 0, "convert": 0, "done_bytes": 0,
            "total_bytes": 0, "final_bytes": 0, "source": "", "exact": False, "speed": 0, "left": None, "parts": "", "file": "",
            "message": "Starting...", "state": "Downloading", "done": False,
            "added": time.time(), "tried": time.time(), "_headers": headers, "_fallbacks": fallbacks,
            "_cookies": cookies, "_attempt": 0, "_cancel": False, "_procs": [], "_running": False}


def work_folder(job_id):
    return OUT / ".working" / job_id


def start(job_id):
    """Start or resume a download."""
    job = JOBS[job_id]
    if job["_running"]:
        return
    job.update(done=False, state="Downloading", message="Starting...", _cancel=False, _procs=[],
               _running=True, log=[], tried=time.time(), speed=0, left=None, convert=0)
    library.save(JOBS)
    threading.Thread(target=run, args=(job_id,), daemon=True).start()


def cancel(job):
    job["_cancel"] = True
    for process in job["_procs"]:
        if process.poll() is None:
            process.kill()


def control(job_id, action):
    job = JOBS.get(job_id)
    if action == "stopall":
        for other in JOBS.values():
            if not other["done"]:
                cancel(other)
    elif action == "clear":
        for key in [k for k, j in JOBS.items() if j["state"] == "Complete" and not j["_running"]]:
            del JOBS[key]
    elif action == "folder" and os.name == "nt":
        os.startfile(OUT)
    elif job and action == "stop":
        cancel(job)
    elif job and action == "resume" and job["done"] and job["state"] != "Complete":
        start(job_id)
    elif job and action in convert.SMALLER and can_shrink(job):
        # A new entry, so the original stays in the list and on disk.
        new_id = uuid.uuid4().hex
        JOBS[new_id] = new_job(job["page"], action, job["_headers"],
                               f"{job['title']} (smaller)", [], [])
        JOBS[new_id]["source"] = job["file"]
        start(new_id)
    elif job and action == "delete":
        cancel(job)
        del JOBS[job_id]
        if not job["_running"]:
            library.discard(work_folder(job_id))
    library.save(JOBS)


def can_shrink(job):
    return (FFMPEG and job["state"] == "Complete" and job["quality"] != "audio"
            and bool(job.get("file")) and Path(job["file"]).is_file())


def converting(job):
    """A progress callback that also says how long the conversion still needs."""
    began = time.monotonic()

    def progress(percent):
        spent = time.monotonic() - began
        left = int(spent * (100 - percent) / percent) if percent > 1 and spent > 3 else None
        job.update(convert=percent, message=f"Converting {percent:.0f}%", left=left)
    return progress


def run_shrink(job, root):
    """Make a smaller copy of a finished video."""
    source, level = Path(job["source"]), job["quality"]
    if not source.is_file():
        raise RuntimeError("The original file is no longer there.")
    seconds = convert.probe(source)[2]
    estimate = convert.smaller_size(level, seconds, source.stat().st_size)
    if not estimate:
        raise RuntimeError("This video is already small, so shrinking it would gain little.")
    check_space(estimate)
    job.update(state="Converting", message="Converting...", download=100,
               total_bytes=estimate, final_bytes=estimate, done_bytes=0)
    out = root / "smaller.mp4"
    if not convert.shrink(source, None, level, out, seconds, converting(job),
                          lambda: job["_cancel"]):
        raise RuntimeError("The video could not be converted.")
    target = convert.free(OUT, f"{source.stem} ({level})", ".mp4")
    convert.move(out, target)
    size = target.stat().st_size
    job.update(state="Complete", done=True, convert=100, file=str(target), exact=True,
               done_bytes=size, total_bytes=size, final_bytes=0,
               message=f"Saved in {OUT}. The original was kept.")


def note(job, source, way, error):
    """Keep what each attempt said, for the report. Link queries can hold private tokens."""
    how = {True: "turbo", False: "normal", None: "as Chrome"}[way]
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    line = f"{source} [{how}] {type(error).__name__}: {text[:300]}"
    job["log"].append(re.sub(r"\?[^\s'\"]+", "?...", line))


def sources_of(url, headers, fallbacks):
    """The page first, then the video streams the browser saw on it."""
    return [(url, headers)] + [(f["url"], {**headers, **extras(f)[0], "Referer": f.get("referer") or url})
                               for f in fallbacks]


def formats(data, url, headers, cookies):
    """The size of each quality, for the window and the extension to show before downloading."""
    fallbacks = [f for f in data.get("fallbacks", []) if web_url(f.get("url"))][:4]
    with tempfile.TemporaryDirectory() as tmp:
        jar = cookie_file(cookies, Path(tmp) / "cookies.txt") if cookies else None
        ways = [False] + ([None] if IMPERSONATE else [])
        attempts = [(u, options(h, jar, way)) for u, h in sources_of(url, headers, fallbacks) for way in ways]
        OUT.mkdir(parents=True, exist_ok=True)
        return choices.build(attempts, shutil.disk_usage(OUT).free)


def run(job_id):
    job = JOBS[job_id]
    CURRENT.job = job
    root = work_folder(job_id)
    error = ""
    try:
        root.mkdir(parents=True, exist_ok=True)
        if job.get("source"):
            run_shrink(job, root)
            library.discard(root)
            return
        url, quality, headers, title = job["page"], job["quality"], job["_headers"], job["title"]
        jar = cookie_file(job["_cookies"], root / "cookies.txt") if job["_cookies"] else None
        # The page first, then the video streams the browser saw on it.
        sources = sources_of(url, headers, job["_fallbacks"])
        # Some sites refuse multiple connections, so each is also tried without turbo.
        # Last, look like Chrome to sites that turn other programs away.
        ways = ([True, False] if ARIA2 else [False]) + ([None] if IMPERSONATE else [])
        attempts = [(u, h, t) for u, h in sources for t in ways]
        # A resumed download goes straight back to the way that was working.
        first = job["_attempt"] if job["_attempt"] < len(attempts) else 0
        for n in [first] + [i for i in range(len(attempts)) if i != first]:
            source, head, turbo = attempts[n]
            if job["_cancel"]:
                break
            work = root / str(n)
            work.mkdir(exist_ok=True)
            job.update(_attempt=n, message="Finding the video...")
            try:
                parts, name = fetch(source, quality, job, head, job["title"] if title else "",
                                    jar, work, turbo)
            except NoSpace as e:
                error = str(e)
                break
            except LiveVideo as e:
                error = str(e)
                note(job, source, turbo, e)
                continue
            except Exception as e:
                if job["_cancel"]:
                    break
                note(job, source, turbo, e)
                error = error or explain(e)  # the page's own error is the clearest
                # Keep a good start for Resume rather than downloading it all again another way.
                if library.bytes_in(work) > 20_000_000:
                    error = explain(e)
                    break
                library.discard(work)
                job.update(done_bytes=0, total_bytes=0, download=0)
                continue
            try:
                convert_stage(parts, name, quality, job, url)
            except Exception as e:
                error = explain(e)
                note(job, source, turbo, e)
                break
            if job["_cancel"]:
                break
            job.update(state="Complete", done=True)
            library.discard(root)
            return
        if job["_cancel"]:
            job.update(message="Stopped", state="Stopped", done=True)
        else:
            job.update(message=f"Failed: {error}", state="Failed", done=True)
    except Exception as e:
        if job["_cancel"]:
            job.update(message="Stopped", state="Stopped", done=True)
        else:
            job.update(message=f"Failed: {explain(e)}", state="Failed", done=True)
    finally:
        (root / "cookies.txt").unlink(missing_ok=True)
        job.update(speed=0, left=None, _running=False)
        if job_id not in JOBS:  # deleted while it was running
            library.discard(root)
        library.save(JOBS)


def convert_stage(parts, name, quality, job, url):
    job.update(download=100, message="Converting...", state="Converting", speed=0, left=None)

    if FFMPEG:
        files, note = convert.finish(parts, name, quality, OUT, converting(job),
                                     lambda: job["_cancel"])
    else:
        files = [convert.keep(p, OUT, name) for p in parts]
        note = " (ffmpeg is missing, so nothing was converted)"
    size = files[0].stat().st_size
    job.update(convert=100, message=f"Saved in {OUT}{note}", file=str(files[0]),
               done_bytes=size, total_bytes=size, exact=True,
               final_bytes=0, left=None)
    if cloud.ENABLED:
        try:
            cloud.add(url, job["title"], quality)
        except Exception:  # the file is saved even if history fails
            job["message"] += " (history not recorded)"


def web_url(value):
    return isinstance(value, str) and urlparse(value).scheme in ("http", "https")


def self_update():
    try:
        updater.install(lambda p: UPDATE.update(message=f"Downloading update {p:.0f}%"))
        UPDATE["message"] = "Installing. Tornado Stream will close and open again by itself."
        threading.Timer(2, quit_app).start()  # the installer replaces this program
    except Exception as e:
        UPDATE["message"] = f"Failed: {e}"


def quit_app():
    global QUITTING
    QUITTING = True
    if WINDOW:
        WINDOW.destroy()
    os._exit(0)


def open_folder():
    if os.name == "nt":
        os.startfile(APP_DIR / "extension")


def close_window(window):
    try:
        window.destroy()
    except Exception:  # already closed by the user
        pass


def open_dialog(job_id):
    """Like IDM, show each download in its own small window."""
    address = f"http://{HOST}:{PORT}/dialog/{job_id}"
    if WINDOW:
        import webview
        old = DIALOGS.pop(job_id, None)
        if old:
            close_window(old)
        DIALOGS[job_id] = webview.create_window("Tornado Stream download", address,
                                                width=540, height=430, on_top=True)
    elif not os.environ.get("NO_BROWSER"):
        webbrowser.open(address)


def show_window():
    if WINDOW:
        WINDOW.restore()
        WINDOW.show()
    else:
        webbrowser.open(f"http://{HOST}:{PORT}")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, body, code=200, kind="application/json"):
        data = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        # Blocks other websites from reaching this server through DNS tricks.
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        if not self.local():
            return self.send({"error": "Forbidden"}, 403)
        if self.path == "/":
            return self.send(window.PAGE, kind="text/html")
        if self.path == "/icon.ico":
            icon = APP_DIR / ("icon.ico" if getattr(sys, "frozen", False) else "windows/icon.ico")
            data = icon.read_bytes() if icon.exists() else b""
            self.send_response(200)
            self.send_header("Content-Type", "image/x-icon")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        if self.path == "/about":
            global EXTENSION_SEEN
            if self.headers.get("X-Tornado-Extension"):
                EXTENSION_SEEN = time.time()
            return self.send({"version": updater.VERSION, "ffmpeg": FFMPEG, "aria2": ARIA2,
                              # An open video page reports in at least this often.
                              "extension": time.time() - EXTENSION_SEEN < 3600,
                              "extensionVersion": updater.extension_version(APP_DIR / "extension"),
                              "folder": str(APP_DIR / "extension")})
        if self.path == "/progress":
            return self.send(UPDATE)
        if self.path == "/update":
            try:
                return self.send(updater.latest())
            except Exception:
                return self.send({"error": "Could not check for updates. No release or no internet."})
        if self.path == "/me":
            email, rows = cloud.session.get("email", ""), []
            if email:
                try:
                    rows = cloud.history()
                except RuntimeError:
                    pass
            return self.send({"enabled": cloud.ENABLED, "email": email, "history": rows})
        if self.path.startswith("/dialog/"):
            return self.send(dialog.PAGE, kind="text/html")
        if self.path == "/downloads.json":
            newest = sorted(JOBS.items(), key=lambda item: -item[1]["added"])
            return self.send({"downloads": [library.public(k, j) for k, j in newest]})
        job_id = self.path.removeprefix("/status/")
        job = JOBS.get(job_id)
        if not job:
            return self.send({"error": "Not found"}, 404)
        self.send(library.public(job_id, job))

    def account(self):
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            message = ""
            if self.path == "/logout":
                cloud.sign_out()
            elif not cloud.ENABLED:
                return self.send({"error": "Accounts are not set up."}, 400)
            elif self.path == "/signup":
                message = cloud.sign_up(data["email"], data["password"])
            else:
                cloud.sign_in(data["email"], data["password"])
        except Exception as e:
            return self.send({"error": str(e)}, 400)
        self.send({"message": message})

    def do_POST(self):
        # Requiring JSON stops other websites from silently submitting links.
        if not self.local() or self.headers.get("Content-Type") != "application/json":
            return self.send({"error": "Forbidden"}, 403)
        if self.path in ("/control", "/open-dialog", "/close") or self.path.startswith("/cancel/"):
            try:
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "{}")
                job_id = str(data.get("id", ""))
            except (ValueError, AttributeError):
                return self.send({"error": "Bad request"}, 400)
            if self.path.startswith("/cancel/"):
                control(self.path.removeprefix("/cancel/"), "stop")
            elif self.path == "/control":
                control(job_id, data.get("action"))
            elif self.path == "/open-dialog" and job_id in JOBS:
                open_dialog(job_id)
            elif self.path == "/close" and job_id in DIALOGS:
                threading.Timer(0.2, close_window, [DIALOGS.pop(job_id)]).start()
            return self.send({})
        if self.path in ("/show", "/quit", "/update", "/folder"):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path == "/update" and not updater.CAN_INSTALL:
                return self.send({"error": "Only the installed Windows app can update itself."}, 400)
            action = {"/show": show_window, "/quit": quit_app, "/update": self_update, "/folder": open_folder}[self.path]
            threading.Timer(0.3, action).start()
            return self.send({})
        if self.path in ("/login", "/signup", "/logout"):
            return self.account()
        if cloud.ENABLED and not cloud.session:
            return self.send({"error": f"Sign in first at http://{HOST}:{PORT}"}, 401)
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            url = data["url"]
            if self.path == "/formats":
                assert urlparse(url).scheme in ("http", "https")
                cookies = [c for c in data.get("cookies", []) if isinstance(c, dict)]
                try:
                    return self.send(formats(data, url, extras(data)[0], cookies))
                except Exception as e:
                    return self.send({"error": explain(e)[:300]}, 200)
            quality = data["quality"]
            assert urlparse(url).scheme in ("http", "https")
            assert quality in ("best", "1080", "720", "480", "audio", *convert.SMALLER)
            fallbacks = [f for f in data.get("fallbacks", []) if web_url(f.get("url"))][:4]
            cookies = [c for c in data.get("cookies", []) if isinstance(c, dict)]
        except Exception:
            return self.send({"error": "Enter a valid http or https link."}, 400)
        job_id = uuid.uuid4().hex
        headers, title = extras(data)
        JOBS[job_id] = new_job(url, quality, headers, title, fallbacks, cookies)
        start(job_id)
        if "fallbacks" in data:  # sent by the browser extension, not by the app's own window
            open_dialog(job_id)
        self.send({"id": job_id})


def main():
    global WINDOW
    # The packaged app has no console, so keep its messages in a log file.
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = open(Path(tempfile.gettempdir()) / "TornadoStream.log", "a",
                                       encoding="utf-8", buffering=1)
    OUT.mkdir(parents=True, exist_ok=True)
    JOBS.update(library.load())
    if getattr(sys, "frozen", False):
        threading.Thread(target=updater.sync_extension, args=(APP_DIR / "extension",), daemon=True).start()
    address = f"http://{HOST}:{PORT}"
    background = "--background" in sys.argv  # used when Windows starts the app at sign-in
    headless = bool(os.environ.get("NO_BROWSER"))
    # On Windows, address reuse would let a second copy take the same port.
    ThreadingHTTPServer.allow_reuse_address = os.name != "nt"
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        # Already running: ask that copy to show its window.
        if not background:
            try:
                request = urllib.request.Request(address + "/show", b"{}",
                                                 {"Content-Type": "application/json"})
                urllib.request.urlopen(request, timeout=5).close()
            except OSError:
                webbrowser.open(address)
        return
    print(f"{address}  Saving to {OUT}", flush=True)
    webview = None
    if not headless:
        try:
            import webview
        except ImportError:
            pass
    if webview:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            WINDOW = webview.create_window("Tornado Stream", address, width=1000, height=640,
                                           hidden=background)

            def closing():
                # Closing only hides the window, so the browser button keeps working.
                if not QUITTING:
                    threading.Timer(0.1, WINDOW.hide).start()
                    return False

            WINDOW.events.closing += closing
            webview.start()
            return
        except Exception as e:  # no WebView2: use the browser instead
            print(f"Window not available: {e}")
            WINDOW = None
            if not background:
                webbrowser.open(address)
            threading.Event().wait()
    if not (headless or background):
        threading.Timer(1, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
