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
sys.path.insert(0, str(ROOT))
import convert  # noqa: E402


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


def check_movie(base, site):
    """A film comes in several qualities. Each must show its real size, and picking a lower one
    must really give a smaller file."""
    pieces = {n: sum(f.stat().st_size for f in site.glob(f"film/s{n}_*.ts")) for n in range(3)}
    found = json.loads(get("/formats", {"url": base + "/film/master.m3u8"}))
    assert "choices" in found, found
    by = {c["quality"]: c for c in found["choices"]}
    for quality, n in (("best", 0), ("720", 1), ("480", 2)):
        assert abs(by[quality]["bytes"] - pieces[n]) < pieces[n] * 0.05, (quality, by[quality], pieces)
    assert "1080" not in by, "1080p is the best here and must not be listed twice"
    assert by["best"]["bytes"] > by["720"]["bytes"] > by["480"]["bytes"], by
    assert by["small"]["download"] is False and by["small"]["bytes"] > 0, by
    big = download({"url": base + "/film/master.m3u8", "quality": "best", "title": "film best"})
    mid = download({"url": base + "/film/master.m3u8", "quality": "720", "title": "film 720"})
    assert Path(mid["file"]).stat().st_size < Path(big["file"]).stat().st_size * 0.6, (big, mid)
    # Not enough room must be said before the download starts, and with a way out.
    assert convert.space_needed([{"ext": "mp4", "protocol": "https"}], 100, "best") == 105
    assert convert.space_needed([{"ext": "mp4", "protocol": "m3u8_native"}], 100, "best") == 200
    assert convert.space_needed([{"ext": "mp4"}, {"ext": "m4a"}], 100, "best") == 200
    assert convert.space_needed([{"ext": "mp4"}], 100, "small", 40) == 140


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
        (site / "film").mkdir()
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=25",
                        "-f", "lavfi", "-i", "sine", "-t", "24", "-filter_complex",
                        "[0:v]split=3[a][b][c];[a]scale=1920:1080[v0];[b]scale=1280:720[v1];[c]scale=854:480[v2]",
                        "-map", "[v0]", "-map", "[v1]", "-map", "[v2]", "-map", "1:a", "-map", "1:a", "-map", "1:a",
                        "-c:v", "libx264", "-preset", "ultrafast", "-b:v:0", "6000k", "-b:v:1", "2500k",
                        "-b:v:2", "900k", "-c:a", "aac", "-b:a", "128k", "-f", "hls", "-hls_time", "4",
                        "-hls_list_size", "0", "-var_stream_map", "v:0,a:0 v:1,a:1 v:2,a:2",
                        "-master_pl_name", "master.m3u8", "-hls_segment_filename", "s%v_%03d.ts", "p%v.m3u8"],
                       check=True, cwd=site / "film")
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
            check_movie(base, site)
            job = download({"url": base + "/split.mpd", "quality": "best", "title": "merged"})
            assert job["convert"] == 100 and job["download"] == 100, job
            download({"url": base + "/nothing.html", "quality": "best", "title": "fallback",
                      "fallbacks": [{"url": base + "/index.m3u8"}],
                      "cookies": [{"domain": "127.0.0.1", "name": "a", "value": "b"}]})
            # Making smaller: while downloading, and afterwards without touching the original.
            subprocess.run(make + ["-vf", "noise=alls=40:allf=t", "-b:v", "6000k",
                                   str(site / "heavy.mp4")], check=True)
            heavy = (site / "heavy.mp4").stat().st_size
            job = download({"url": base + "/heavy.mp4", "quality": "smallest"})
            assert Path(job["file"]).stat().st_size < heavy / 2, (job, heavy)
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
            assert any(f.endswith("best.mp4") and f.startswith("sample") for f in files), files
            assert any(f.endswith(".mp3") for f in files), files
            assert any(f.startswith("My stream 100 [") for f in files), files
            assert any(f.startswith("fallback [") for f in files), files
            merged = next(f for f in files if f.startswith("merged ["))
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
