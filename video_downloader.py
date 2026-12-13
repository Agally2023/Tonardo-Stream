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
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

# The Windows .exe has no console window of its own.
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = open(Path.home() / ".tornado_stream.log", "w", encoding="utf-8", errors="replace")
if os.name == "nt":
    class HiddenPopen(subprocess.Popen):
        """Stops ffmpeg, Deno and aria2 from flashing console windows."""
        def __init__(self, *args, **kwargs):
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            super().__init__(*args, **kwargs)

    subprocess.Popen = HiddenPopen  # must happen before yt-dlp is imported

try:
    import yt_dlp
except ImportError:
    raise SystemExit('yt-dlp is missing. Run: pip install -U "yt-dlp[default]"')

import cloud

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

PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tornado Stream</title>
<style>
body{font-family:system-ui,sans-serif;max-width:560px;margin:auto;padding:16px;background:#111;color:#eee}
input,select,button{width:100%;box-sizing:border-box;font-size:16px;padding:12px;margin:6px 0;border-radius:8px;border:1px solid #444;background:#1c1c1c;color:#eee}
button{background:#2563eb;border:0;font-weight:600}
.job{background:#1c1c1c;border-radius:8px;padding:10px;margin-top:10px;overflow-wrap:anywhere}
progress{width:100%}
</style>
<h2>Tornado Stream</h2>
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
<script>
async function me(){
  const m=await (await fetch('/me')).json(); if(!m.enabled)return;
  const $=id=>document.getElementById(id);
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
async function go(){
  const url=document.getElementById('url').value.trim(); if(!url)return;
  const r=await fetch('/download',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({url,quality:document.getElementById('q').value})});
  const d=await r.json(); if(d.error){alert(d.error);return}
  const el=document.createElement('div'); el.className='job';
  const name=document.createElement('div'), bar=document.createElement('progress'), st=document.createElement('small');
  name.textContent=url; bar.max=100; bar.value=0; el.append(name,bar,st);
  document.getElementById('list').prepend(el);
  document.getElementById('url').value='';
  const t=setInterval(async()=>{
    const j=await (await fetch('/status/'+d.id)).json();
    name.textContent=j.title||url; bar.value=j.percent; st.textContent=j.message;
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
    for key, name in (("referer", "Referer"), ("userAgent", "User-Agent")):
        value = data.get(key)
        if isinstance(value, str) and value.isprintable() and value:
            headers[name] = value[:2000]
    title = data.get("title")
    return headers, clean_title(title) if isinstance(title, str) else ""


def options(url, quality, job, turbo, headers, title):
    def progress(d):
        job["title"] = title or d.get("info_dict", {}).get("title", "")
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if d["status"] == "downloading" and total:
            job["percent"] = d["downloaded_bytes"] * 100 / total
            job["message"] = f"Downloading {job['percent']:.0f}%"
        elif d["status"] == "finished":
            job["message"] = "Processing..."

    # A bare stream is usually called "master" or "index", so prefer the page title.
    name = (f"{title} [{hashlib.sha1(url.encode()).hexdigest()[:8]}]" if title
            else "%(title).80B [%(id)s]")
    opts = {
        "outtmpl": str(OUT / f"{name} {quality}.%(ext)s"),
        "http_headers": headers,
        "noplaylist": True,
        "progress_hooks": [progress],
        "quiet": True,
        "noprogress": True,
        # Streams split into pieces are fetched several at a time.
        "concurrent_fragment_downloads": 8,
    }
    if turbo:
        # aria2 splits ordinary files across connections, as IDM does.
        opts["external_downloader"] = {"http": "aria2c"}
        opts["external_downloader_args"] = {"aria2c": ["-x8", "-s8", "-k1M"]}
    if quality == "audio":
        opts["format"] = "bestaudio/best"
        if FFMPEG:
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3"}]
    else:
        # A sort preference picks the closest match even if a site lacks that size.
        if quality != "best":
            opts["format_sort"] = [f"res:{quality}"]
        # Merging separate video and audio streams needs ffmpeg.
        opts["format"] = "bv*+ba/b" if FFMPEG else "b"
    return opts


def run(url, quality, job, headers, title):
    # Some sites refuse multiple connections, so fall back to a normal download.
    for turbo in ([True, False] if ARIA2 else [False]):
        if turbo:
            job["message"] = "Downloading (turbo)..."
        try:
            with yt_dlp.YoutubeDL(options(url, quality, job, turbo, headers, title)) as ydl:
                info = ydl.extract_info(url, download=True)
            job.update(title=title or info.get("title", url), percent=100,
                       message=f"Saved in {OUT}")
            if cloud.ENABLED:
                try:
                    cloud.add(url, job["title"], quality)
                except Exception:  # the file is saved even if history fails
                    job["message"] += " (history not recorded)"
            break
        except Exception as e:
            job["message"] = f"Failed: {e}" if not turbo else "Retrying..."
    job["done"] = True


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
        if self.path == "/me":
            email, rows = cloud.session.get("email", ""), []
            if email:
                try:
                    rows = cloud.history()
                except RuntimeError:
                    pass
            return self.send({"enabled": cloud.ENABLED, "email": email, "history": rows})
        job = JOBS.get(self.path.removeprefix("/status/"))
        self.send(job or {"error": "Not found"}, 200 if job else 404)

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
        if self.path in ("/login", "/signup", "/logout"):
            return self.account()
        if cloud.ENABLED and not cloud.session:
            return self.send({"error": f"Sign in first at http://{HOST}:{PORT}"}, 401)
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            url, quality = data["url"], data["quality"]
            assert urlparse(url).scheme in ("http", "https")
            assert quality in ("best", "1080", "720", "480", "audio")
        except Exception:
            return self.send({"error": "Enter a valid http or https link."}, 400)
        job_id = uuid.uuid4().hex
        JOBS[job_id] = {"title": "", "percent": 0, "message": "Starting...", "done": False}
        threading.Thread(target=run, args=(url, quality, JOBS[job_id], *extras(data)),
                         daemon=True).start()
        self.send({"id": job_id})


def run_overlay(server, address):
    """Windows: show the floating button and serve the page in the background."""
    import overlay
    overlay.make_dpi_aware()

    class App:
        def start(self, url, quality):
            if cloud.ENABLED and not cloud.session:
                webbrowser.open(address)
                return {"message": "Sign in on the page that opened, then try again.", "done": True}
            return overlay.start_job(run, JOBS, url, quality)

        def open_page(self):
            webbrowser.open(address)

        def open_folder(self):
            os.startfile(OUT)

        def quit(self):
            os._exit(0)

    threading.Thread(target=server.serve_forever, daemon=True).start()
    overlay.Button(App()).run()


if __name__ == "__main__":
    use_overlay = os.name == "nt" and not os.environ.get("NO_OVERLAY")
    OUT.mkdir(parents=True, exist_ok=True)
    address = f"http://{HOST}:{PORT}"
    # On Windows, address reuse would let a second copy take the same port.
    ThreadingHTTPServer.allow_reuse_address = os.name != "nt"
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print(f"Tornado Stream is already running at {address}")
        if not use_overlay:
            webbrowser.open(address)
        raise SystemExit
    print(f"Open {address}  (Ctrl+C to stop)\nSaving to {OUT}")
    if not FFMPEG:
        print("ffmpeg not found: quality may be limited and audio won't convert to MP3.")
    if not ARIA2:
        print("aria2 not found: turbo mode is off.")
    # With the floating button there is no need to open a web page.
    if not (use_overlay or os.environ.get("NO_BROWSER")):
        threading.Timer(1, webbrowser.open, [address]).start()
    sys.stdout.flush()
    try:
        if use_overlay:
            run_overlay(server, address)
        else:
            server.serve_forever()
    except KeyboardInterrupt:
        pass
