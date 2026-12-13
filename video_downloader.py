#!/usr/bin/env python3
"""Tornado Stream: a local web page on top of yt-dlp.

Setup:  pip install -U "yt-dlp[default]"   (also install ffmpeg and Deno)
Turbo:  install aria2 to download files over several connections at once.
Run:    python video_downloader.py
Only download content you own or have permission to save.
"""
import json
import os
import shutil
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    import yt_dlp
except ImportError:
    raise SystemExit('yt-dlp is missing. Run: pip install -U "yt-dlp[default]"')

HOST, PORT = "127.0.0.1", int(os.environ.get("PORT", 8765))
ANDROID = Path.home() / "storage" / "downloads"   # Termux
BASE = ANDROID if ANDROID.exists() else Path.home() / "Downloads"
OUT = BASE / "TornadoStream"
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
<div id="list"></div>
<script>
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
    if(j.done)clearInterval(t);
  },1000);
}
</script>"""


def options(quality, job, turbo):
    def progress(d):
        job["title"] = d.get("info_dict", {}).get("title", "")
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if d["status"] == "downloading" and total:
            job["percent"] = d["downloaded_bytes"] * 100 / total
            job["message"] = f"Downloading {job['percent']:.0f}%"
        elif d["status"] == "finished":
            job["message"] = "Processing..."

    opts = {
        "outtmpl": str(OUT / f"%(title).80B [%(id)s] {quality}.%(ext)s"),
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


def run(url, quality, job):
    # Some sites refuse multiple connections, so fall back to a normal download.
    for turbo in ([True, False] if ARIA2 else [False]):
        if turbo:
            job["message"] = "Downloading (turbo)..."
        try:
            with yt_dlp.YoutubeDL(options(quality, job, turbo)) as ydl:
                info = ydl.extract_info(url, download=True)
            job.update(title=info.get("title", url), percent=100,
                       message=f"Saved in {OUT}")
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
        job = JOBS.get(self.path.removeprefix("/status/"))
        self.send(job or {"error": "Not found"}, 200 if job else 404)

    def do_POST(self):
        # Requiring JSON stops other websites from silently submitting links.
        if not self.local() or self.headers.get("Content-Type") != "application/json":
            return self.send({"error": "Forbidden"}, 403)
        try:
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            url, quality = data["url"], data["quality"]
            assert urlparse(url).scheme in ("http", "https")
            assert quality in ("best", "1080", "720", "480", "audio")
        except Exception:
            return self.send({"error": "Enter a valid http or https link."}, 400)
        job_id = uuid.uuid4().hex
        JOBS[job_id] = {"title": "", "percent": 0, "message": "Starting...", "done": False}
        threading.Thread(target=run, args=(url, quality, JOBS[job_id]), daemon=True).start()
        self.send({"id": job_id})


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    address = f"http://{HOST}:{PORT}"
    print(f"Open {address}  (Ctrl+C to stop)\nSaving to {OUT}")
    if not FFMPEG:
        print("ffmpeg not found: quality may be limited and audio won't convert to MP3.")
    if not ARIA2:
        print("aria2 not found: turbo mode is off.")
    threading.Timer(1, webbrowser.open, [address]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
