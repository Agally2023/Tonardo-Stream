"""Starts the app and downloads sample videos served on this computer.

Usage: python tests/smoke.py <command that starts the app>
Needs ffmpeg on PATH to make the samples.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = "http://127.0.0.1:8799"


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def get(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(APP + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as r:
        return r.read()


def download(body):
    job_id = json.loads(get("/download", body))["id"]
    for _ in range(120):
        job = json.loads(get("/status/" + job_id))
        if job["done"]:
            assert not job["message"].startswith("Failed"), job
            return job
        time.sleep(1)
    raise AssertionError("download timed out")


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        site, home = tmp / "site", tmp / "home"
        site.mkdir()
        (home / "Downloads").mkdir(parents=True)
        make = ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25",
                "-f", "lavfi", "-i", "sine", "-t", "4", "-pix_fmt", "yuv420p"]
        subprocess.run(make + [str(site / "sample.mp4")], check=True)
        subprocess.run(make + ["-f", "hls", "-hls_time", "1", "-hls_list_size", "0",
                               str(site / "index.m3u8")], check=True)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"

        env = dict(os.environ, PORT="8799", NO_BROWSER="1", NO_OVERLAY="1", HOME=str(home), USERPROFILE=str(home))
        log = tmp / "app.log"
        with open(log, "w") as out:
            app = subprocess.Popen(sys.argv[1:], env=env, stdout=out, stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                try:
                    get("/")
                    break
                except OSError:
                    time.sleep(1)
            download({"url": base + "/sample.mp4", "quality": "best"})
            download({"url": base + "/sample.mp4", "quality": "audio"})
            download({"url": base + "/index.m3u8", "quality": "best",
                      "title": 'My: "stream" 100%', "referer": base + "/"})
            files = sorted(p.name for p in (home / "Downloads" / "TornadoStream").iterdir())
            print(files)
            assert any(f.endswith("best.mp4") and f.startswith("sample") for f in files), files
            assert any(f.endswith(".mp3") for f in files), files
            assert any(f.startswith("My stream 100 [") for f in files), files
        finally:
            app.kill()
            app.wait()
            server.shutdown()
            text = log.read_text(errors="replace")
            own_log = home / ".tornado_stream.log"  # the windowless .exe writes here
            if own_log.exists():
                text += own_log.read_text(errors="replace")
            print(text)
        assert "not found" not in text, "a bundled tool is missing"
        print("Smoke test passed")


if __name__ == "__main__":
    main()
