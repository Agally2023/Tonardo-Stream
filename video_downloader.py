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

import cloud
import convert
import dialog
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

PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="/icon.ico">
<title>Tornado Stream</title>
<style>
body{font-family:system-ui,sans-serif;max-width:560px;margin:auto;padding:16px;background:#111;color:#eee}
input,select,button{width:100%;box-sizing:border-box;font-size:16px;padding:12px;margin:6px 0;border-radius:8px;border:1px solid #444;background:#1c1c1c;color:#eee}
button{background:#2563eb;border:0;font-weight:600}
.job{background:#1c1c1c;border-radius:8px;padding:10px;margin-top:10px;overflow-wrap:anywhere}
progress{width:100%;accent-color:#22c55e}
nav{display:flex;gap:6px}nav button{background:#1c1c1c}nav button.on{background:#16a34a}
.stage{display:flex;gap:8px;align-items:center;font-size:13px}.stage span{width:90px}
</style>
<h2>Tornado Stream</h2>
<nav><button id="t1" class="on" onclick="tab(1)">Download</button><button id="t2" onclick="tab(2)">Update</button></nav>
<section id="p2" hidden>
<p id="version">Version</p>
<button onclick="check()">Check for updates</button>
<button id="install" hidden onclick="install()">Download and install</button>
<p id="upd"></p>
<button onclick="post('/quit')">Exit Tornado Stream</button>
</section>
<section id="p1">
<div class="job"><b id="ext">Browser button: checking...</b>
<div id="setup" hidden><p>The floating button comes from the browser extension, which you add once:</p>
<ol><li>Open <code>chrome://extensions</code> (Edge: <code>edge://extensions</code>).</li>
<li>Turn on <b>Developer mode</b>.</li><li>Click <b>Load unpacked</b> and choose this folder:<br><code id="folder"></code></li>
<li>Reload your video pages.</li></ol>
<button onclick="post('/folder')">Open the extension folder</button></div></div>
<input id="url" type="url" placeholder="Paste a video link">
<select id="q">
<option value="best">Best quality</option><option value="1080">Up to 1080p</option>
<option value="720">Up to 720p</option><option value="480">Up to 480p</option>
<option value="audio">Audio only</option></select>
<button onclick="go()">Download</button>
<div id="account" hidden>
<p id="who"></p>
<div id="login">
<input id="email" type="email" placeholder="Email" autocomplete="username">
<input id="password" type="password" placeholder="Password" autocomplete="current-password">
<button onclick="auth('/login')">Sign in</button><button onclick="auth('/signup')">Create account</button>
</div>
<button id="logout" onclick="auth('/logout')">Sign out</button>
<div id="history"></div></div>
<div id="list"></div>
</section>
<script>
const $=id=>document.getElementById(id);
const post=(path,body={})=>fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}).then(r=>r.json());
function tab(n){for(const i of[1,2]){$('p'+i).hidden=i!==n;$('t'+i).className=i===n?'on':''}}
async function check(){
  $('upd').textContent='Checking...';
  const u=await (await fetch('/update')).json();
  if(u.error){$('upd').textContent=u.error;return}
  $('version').textContent='Version '+u.current;
  $('upd').textContent=u.newer?'Version '+u.latest+' is available.':'You have the latest version.';
  $('install').hidden=!(u.newer&&u.install);
  if(u.newer&&!u.install)$('upd').textContent+=' Get it from '+u.page;
}
async function install(){
  $('install').hidden=true; await post('/update');
  const t=setInterval(async()=>{const s=await (await fetch('/progress')).json();
    $('upd').textContent=s.message; if(s.message.startsWith('Failed'))clearInterval(t)},1000);
}
async function me(){
  const m=await (await fetch('/me')).json(); if(!m.enabled)return;
  $('account').hidden=false; $('login').hidden=!!m.email; $('logout').hidden=!m.email;
  $('who').textContent=m.email?'Signed in as '+m.email:'Sign in to download';
  $('history').replaceChildren(...m.history.map(h=>{
    const d=document.createElement('div'); d.className='job'; d.textContent=h.title; return d}));
}
async function auth(path){
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({email:document.getElementById('email').value,
      password:document.getElementById('password').value})});
  const d=await r.json(); document.getElementById('password').value='';
  if(d.error||d.message)alert(d.error||d.message);
  me();
}
me();
async function extension(){
  const a=await (await fetch('/about')).json();
  $('ext').textContent=a.extension?'Browser button: connected':'Browser button: not connected yet';
  $('setup').hidden=a.extension; $('folder').textContent=a.folder;
}
extension(); setInterval(extension,3000); check();
async function go(){
  const url=document.getElementById('url').value.trim(); if(!url)return;
  const r=await fetch('/download',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({url,quality:document.getElementById('q').value})});
  const d=await r.json(); if(d.error){alert(d.error);return}
  const el=document.createElement('div'); el.className='job';
  const name=document.createElement('div'), st=document.createElement('small');
  name.textContent=url; el.append(name);
  const [down,conv]=['1. Download','2. Convert'].map(label=>{
    const row=document.createElement('div'), text=document.createElement('span'), bar=document.createElement('progress');
    row.className='stage'; text.textContent=label; bar.max=100; bar.value=0; row.append(text,bar); el.append(row); return bar});
  el.append(st);
  document.getElementById('list').prepend(el);
  document.getElementById('url').value='';
  const t=setInterval(async()=>{
    const j=await (await fetch('/status/'+d.id)).json();
    name.textContent=j.title||url; down.value=j.download; conv.value=j.convert; st.textContent=j.message;
    if(j.done){clearInterval(t);me()}
  },1000);
}
</script>"""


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
        select["format_sort"] = [f"res:{quality}"]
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
    ids = [f["format_id"] for f in chosen]
    job["title"] = title or info.get("title") or url
    # A bare stream is usually called "master" or "index", so prefer the page title.
    name = (f"{title} [{hashlib.sha1(url.encode()).hexdigest()[:8]}]" if title else
            clean_title(f"{info.get('title') or 'video'}") + f" [{clean_title(str(info.get('id')))[:20]}]")
    part = {"n": 0}

    def show(got, total):
        done = (part["n"] + min(1, got / total)) * 100 / len(ids)
        job.update(done_bytes=got, total_bytes=int(total), download=min(99, done))
        job["message"] = f"Downloading {job['download']:.0f}%"

    def watch_aria2(stop):
        while not stop.wait(0.7):
            for control in work.glob("*.aria2"):
                found = dialog.aria2_progress(control)
                if found:
                    show(*found)

    def progress(d):
        if job["_cancel"]:
            raise Cancelled()
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if d["status"] == "finished":
            part["n"] += 1
            if d.get("total_bytes"):
                job.update(done_bytes=d["total_bytes"], total_bytes=d["total_bytes"])
            job["download"] = part["n"] * 100 / len(ids)
        elif total:
            show(d.get("downloaded_bytes", 0), total)

    get = dict(options(headers, cookies, turbo), format=",".join(ids),
               outtmpl=str(work / "part.%(format_id)s.%(ext)s"), progress_hooks=[progress])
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


def new_job(url, title, streams):
    return {"title": title, "page": url, "streams": streams, "version": updater.VERSION, "log": [],
            "download": 0, "convert": 0, "done_bytes": 0, "total_bytes": 0, "message": "Starting...",
            "done": False, "_cancel": False, "_procs": []}


def cancel(job):
    job["_cancel"] = True
    for process in job["_procs"]:
        if process.poll() is None:
            process.kill()


def note(job, source, way, error):
    """Keep what each attempt said, for the report. Link queries can hold private tokens."""
    how = {True: "turbo", False: "normal", None: "as Chrome"}[way]
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(error))
    line = f"{source} [{how}] {type(error).__name__}: {text[:300]}"
    job["log"].append(re.sub(r"\?[^\s'\"]+", "?...", line))


def run(url, quality, job, headers, title, fallbacks=(), cookies=()):
    CURRENT.job = job
    OUT.mkdir(parents=True, exist_ok=True)
    error = ""
    with tempfile.TemporaryDirectory(dir=OUT, prefix=".working-", ignore_cleanup_errors=True) as tmp:
        jar = cookie_file(cookies, Path(tmp) / "cookies.txt") if cookies else None
        # The page first, then the video streams the browser saw on it.
        sources = [(url, headers)] + [(f["url"], {**headers, **extras(f)[0],
                                                  "Referer": f.get("referer") or url})
                                      for f in fallbacks]
        # Some sites refuse multiple connections, so each is also tried without turbo.
        # Last, look like Chrome to sites that turn other programs away.
        ways = ([True, False] if ARIA2 else [False]) + ([None] if IMPERSONATE else [])
        attempts = [(u, h, t) for u, h in sources for t in ways]
        for n, (source, head, turbo) in enumerate(attempts):
            if job["_cancel"]:
                break
            work = Path(tmp) / str(n)
            work.mkdir()
            job.update(download=0, done_bytes=0, total_bytes=0, message="Finding the video...")
            try:
                parts, name = fetch(source, quality, job, head, title, jar, work, turbo)
            except LiveVideo as e:
                error = str(e)
                note(job, source, turbo, e)
                continue
            except Exception as e:
                note(job, source, turbo, e)
                error = error or explain(e)  # the page's own error is the clearest
                continue
            try:
                convert_stage(parts, name, quality, job, url)
            except Exception as e:
                error = explain(e)
                note(job, source, turbo, e)
                break
            if job["_cancel"]:
                break
            return job.update(done=True)
    job.update(message="Cancelled" if job["_cancel"] else f"Failed: {error}", done=True)


def convert_stage(parts, name, quality, job, url):
    job.update(download=100, message="Converting...")

    def progress(percent):
        job.update(convert=percent, message=f"Converting {percent:.0f}%")

    if FFMPEG:
        _, note = convert.finish(parts, name, quality, OUT, progress)
    else:
        for p in parts:
            convert.keep(p, OUT, name)
        note = " (ffmpeg is missing, so nothing was converted)"
    job.update(convert=100, message=f"Saved in {OUT}{note}")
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


def open_dialog(job_id):
    """Like IDM, show each download from the browser in its own small window."""
    address = f"http://{HOST}:{PORT}/dialog/{job_id}"
    if WINDOW:
        import webview
        webview.create_window("Tornado Stream download", address, width=480, height=470, on_top=True)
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
            return self.send(PAGE, kind="text/html")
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
        job = JOBS.get(self.path.removeprefix("/status/"))
        if not job:
            return self.send({"error": "Not found"}, 404)
        self.send({k: v for k, v in job.items() if not k.startswith("_")})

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
        if self.path == "/downloads" or self.path.startswith("/cancel/"):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            job = JOBS.get(self.path.removeprefix("/cancel/"))
            if job:
                cancel(job)
            elif self.path == "/downloads" and os.name == "nt":
                os.startfile(OUT)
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
            url, quality = data["url"], data["quality"]
            assert urlparse(url).scheme in ("http", "https")
            assert quality in ("best", "1080", "720", "480", "audio")
            fallbacks = [f for f in data.get("fallbacks", []) if web_url(f.get("url"))][:4]
            cookies = [c for c in data.get("cookies", []) if isinstance(c, dict)]
        except Exception:
            return self.send({"error": "Enter a valid http or https link."}, 400)
        job_id = uuid.uuid4().hex
        headers, title = extras(data)
        JOBS[job_id] = new_job(url, title, len(fallbacks))
        threading.Thread(target=run, daemon=True,
                         args=(url, quality, JOBS[job_id], headers, title, fallbacks, cookies)).start()
        if "fallbacks" in data:  # sent by the browser extension, not by the app's own page
            open_dialog(job_id)
        self.send({"id": job_id})


def main():
    global WINDOW
    # The packaged app has no console, so keep its messages in a log file.
    if sys.stdout is None or sys.stderr is None:
        sys.stdout = sys.stderr = open(Path(tempfile.gettempdir()) / "TornadoStream.log", "a",
                                       encoding="utf-8", buffering=1)
    OUT.mkdir(parents=True, exist_ok=True)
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
            WINDOW = webview.create_window("Tornado Stream", address, width=520, height=720,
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
