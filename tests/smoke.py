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
ROOT = Path(__file__).resolve().parent.parent


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != "/slow.mp4":
            return super().do_GET()
        # A large "movie" served slowly, with ranges so that aria2 can split it.
        total, start, end = 40_000_000, 0, 40_000_000 - 1
        wanted = self.headers.get("Range", "")
        if wanted.startswith("bytes="):
            first, _, last = wanted[6:].partition("-")
            start, end = int(first), int(last) if last else end
        self.send_response(206 if wanted else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if wanted:
            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
        self.end_headers()
        try:
            for sent in range(start, end + 1, 65536):
                self.wfile.write(b"0" * min(65536, end + 1 - sent))
                time.sleep(0.05)
        except OSError:
            pass  # the download was cancelled


def get(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(APP + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as r:
        return r.read()


def result(body):
    job_id = json.loads(get("/download", body))["id"]
    for _ in range(120):
        job = json.loads(get("/status/" + job_id))
        if job["done"]:
            return job
        time.sleep(1)
    raise AssertionError("download timed out")


def download(body):
    job = result(body)
    assert not job["message"].startswith("Failed"), job
    return job


def check_names():
    import naming
    for title, host, want in [
        ("Watch Inception (2010) Online Free - 123Movies", "123movies.to", "Inception (2010)"),
        ("Inception 2010 Full Movie | HD - Putlocker", "putlocker.vip", "Inception 2010"),
        ("Download Breaking Bad S01E02 Free Online | FMovies", "fmovies.ps", "Breaking Bad S01E02"),
        ("Big Buck Bunny - YouTube", "www.youtube.com", "Big Buck Bunny"),
        ("Born Free (1966) [HD]", "x.com", "Born Free (1966)"),
        ("Movie.Name.2020.1080p.WEB-DL.x264-YIFY.mp4", "", "Movie Name 2020"),
        ("master", "a.com", ""), ("index.m3u8", "a.com", ""), ("3f9a8c7d2b1e4f60", "a.com", ""),
        ("Watch Movies Online Free - 123Movies", "123movies.to", ""),
        ("Tom &amp; Jerry (2021) - Watch Online", "site.tv", "Tom & Jerry (2021)")]:
        assert naming.tidy(title, host) == want, (title, naming.tidy(title, host))


def check_sizes(base, site):
    """The size shown before downloading is right, and time left follows the real speed."""
    try:
        import sizing
        from yt_dlp import YoutubeDL
    except ImportError:
        return
    pieces = sum(p.stat().st_size for p in site.glob("index*.ts"))
    with YoutubeDL({"quiet": True}) as ydl:
        stream = {"protocol": "m3u8_native", "url": base + "/index.m3u8", "http_headers": {}}
        assert sizing.measure(ydl, [stream], None) == ([pieces], True)
        file = {"protocol": "http", "url": base + "/slow.bin", "http_headers": {}}
        (site / "slow.bin").write_bytes(b"x" * 12345)
        assert sizing.measure(ydl, [file], None) == ([12345], True)
        # A two hour film in 1200 pieces is measured from a sample, so it says "about".
        (site / "long.m3u8").write_text("#EXTM3U\n" + "#EXTINF:6,\nindex0.ts\n" * 1200
                                        + "#EXT-X-ENDLIST\n")
        stream["url"] = base + "/long.m3u8"
        each = (site / "index0.ts").stat().st_size
        assert sizing.measure(ydl, [stream], None) == ([each * 1200], False)
    speed = sizing.Speed()
    speed.update(0, 9_000_000_000, now=0)
    assert speed.update(50_000_000, 9_000_000_000, now=10) == (5_000_000, 1790)


def check_versions_and_sync():
    """Every version number must match, or updates are missed."""
    sys.path.insert(0, str(ROOT))
    import updater
    version = updater.VERSION
    assert updater.extension_version(ROOT / "extension") == version
    assert f"AppVersion={version}\n" in (ROOT / "windows/installer.iss").read_text()
    assert f'versionName = "{version}"' in (ROOT / "android/app/build.gradle.kts").read_text()
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "unzipped" / "TornadoStream-extension"
        copy.mkdir(parents=True)
        (copy / "manifest.json").write_text('{"name": "Tornado Stream", "version": "2.4"}')
        assert updater.sync_extension(ROOT / "extension", [Path(tmp)]) == [copy]
        assert updater.extension_version(copy) == version and (copy / "sniff.js").exists()


def main():
    check_versions_and_sync()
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
        # Run inside the folder: on Windows ffmpeg otherwise puts the pieces elsewhere.
        subprocess.run(make + ["-f", "dash", "split.mpd"], check=True, cwd=site)
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_port}"

        env = dict(os.environ, PORT="8799", NO_BROWSER="1", HOME=str(home), USERPROFILE=str(home))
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
            job = download({"url": base + "/index.m3u8", "quality": "best",
                            "title": 'My: "stream" 100%', "referer": base + "/"})
            check_sizes(base, site)
            check_names()
            job = download({"url": base + "/split.mpd", "quality": "best", "title": "merged"})
            assert job["convert"] == 100 and job["download"] == 100, job
            download({"url": base + "/nothing.html", "quality": "best", "title": "fallback",
                      "fallbacks": [{"url": base + "/index.m3u8"}],
                      "cookies": [{"domain": "127.0.0.1", "name": "a", "value": "b"}]})
            # A sound file such as mp3 downloads as it is, and is not mistaken for a failed video.
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "sine=d=4",
                            "-b:a", "128k", str(site / "song.mp3")], check=True)
            job = download({"url": base + "/song.mp3", "quality": "best", "title": "My song"})
            assert job["file"].endswith("My song.mp3") and job["message"].startswith("Saved"), job
            assert "could not" not in job["message"], job
            assert Path(job["file"]).stat().st_size == (site / "song.mp3").stat().st_size, job
            # Making smaller: while downloading, and afterwards without touching the original.
            subprocess.run(make + ["-vf", "noise=alls=40:allf=t", "-b:v", "6000k",
                                   str(site / "heavy.mp4")], check=True)
            heavy = (site / "heavy.mp4").stat().st_size
            job = download({"url": base + "/heavy.mp4", "quality": "smallest"})
            assert Path(job["file"]).stat().st_size < heavy / 2, (job, heavy)
            # The size chosen in Options is used when the browser button sends none.
            assert json.loads(get("/settings"))["quality"] == "small"
            get("/settings", {"quality": "smallest"})
            job = download({"url": base + "/heavy.mp4", "title": "default size", "quality": "default"})
            assert job["quality"] == "smallest", job
            assert Path(job["file"]).stat().st_size < (site / "heavy.mp4").stat().st_size / 2, job
            get("/settings", {"quality": "best"})
            job = download({"url": base + "/heavy.mp4", "quality": "best", "title": "keep me"})
            original = Path(job["file"])
            get("/control", {"id": job["id"], "action": "smallest"})
            for _ in range(60):
                copies = [j for j in json.loads(get("/downloads.json"))["downloads"]
                          if j["source"] == str(original)]
                if copies and copies[0]["done"]:
                    break
                time.sleep(1)
            assert copies and copies[0]["state"] == "Complete", copies
            assert original.stat().st_size == heavy, "the original changed"
            assert Path(copies[0]["file"]).stat().st_size < heavy / 2, (copies, heavy)
            # A broadcast that has not ended must say so instead of recording for ever.
            playlist = (site / "index.m3u8").read_text().replace("#EXT-X-ENDLIST", "")
            (site / "live.m3u8").write_text(playlist)
            message = result({"url": base + "/live.m3u8", "quality": "best"})["message"]
            assert "live broadcast" in message, message
            message = result({"url": base + "/missing", "quality": "best"})["message"]
            assert "refused" in message, message
            # The download window, a readable report, and Cancel.
            assert b"Copy report" in get("/dialog/x")
            job = result({"url": base + "/missing?token=secret", "quality": "best"})
            assert job["log"] and "secret" not in "".join(job["log"]), job["log"]
            slow = json.loads(get("/download", {"url": base + "/slow.mp4", "quality": "best"}))["id"]
            for _ in range(60):
                job = json.loads(get("/status/" + slow))
                if job["done_bytes"]:
                    break
                time.sleep(0.5)
            assert 0 < job["done_bytes"] < job["total_bytes"] == 40_000_000, job
            get("/cancel/" + slow, {})
            for _ in range(30):
                job = json.loads(get("/status/" + slow))
                if job["done"]:
                    break
                time.sleep(0.5)
            assert job["message"] == "Stopped" and job["exact"], job
            # Stop keeps what arrived, and Resume carries on from there.
            arrived, size = job["done_bytes"], job["total_bytes"]
            assert size == 40_000_000 and arrived > 0, job
            get("/control", {"id": slow, "action": "resume"})
            for _ in range(90):
                job = json.loads(get("/status/" + slow))
                if job["done"]:
                    break
                time.sleep(1)
            assert job["state"] == "Complete" and job["total_bytes"] == size, job
            assert any(d["id"] == slow for d in json.loads(get("/downloads.json"))["downloads"])
            saved = json.loads((home / ".tornado_stream_downloads.json").read_text())
            assert saved[slow]["state"] == "Complete" and "_cookies" not in saved[slow]
            get("/control", {"id": slow, "action": "delete"})
            assert b"Add URL" in get("/") and b"Resume capability" in get("/dialog/x")
            about = json.loads(get("/about"))
            assert about["ffmpeg"] and about["aria2"], "a bundled tool is missing"
            files = sorted(p.name for p in (home / "Downloads" / "TornadoStream").iterdir())
            print(files)
            assert "sample.mp4" in files, files
            assert any(f.endswith(".mp3") for f in files), files
            assert "My stream 100.mp4" in files, files
            assert "fallback.mp4" in files, files
            merged = "merged.mp4"
            streams = subprocess.run(["ffmpeg", "-i", str(home / "Downloads" / "TornadoStream" / merged)],
                                     capture_output=True, text=True).stderr
            assert "Video:" in streams and "Audio:" in streams, streams
        finally:
            app.kill()
            app.wait()
            server.shutdown()
            text = log.read_text(errors="replace")
            print(text)
        print("Smoke test passed")


if __name__ == "__main__":
    main()
