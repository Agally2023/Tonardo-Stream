"""Stage 2: turns the downloaded parts into the finished file, reporting progress."""
import re
import shutil
import subprocess
from pathlib import Path

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flashes on Windows


def probe(path):
    """Return (has_video, has_audio, seconds) from ffmpeg's description of a file."""
    text = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path)], capture_output=True,
                          text=True, errors="replace", creationflags=HIDDEN).stderr
    time = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    seconds = int(time[1]) * 3600 + int(time[2]) * 60 + float(time[3]) if time else 0
    video = any("Video:" in line and "attached pic" not in line for line in text.splitlines())
    return video, "Audio:" in text, seconds


def ffmpeg(args, output, seconds, progress):
    command = ["ffmpeg", "-y", "-nostdin", "-loglevel", "error", "-nostats",
               "-progress", "pipe:1", *args, str(output)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          text=True, creationflags=HIDDEN) as run:
        for line in run.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and value.isdigit() and seconds:
                progress(min(99, int(value) / 10000 / seconds))
    ok = run.returncode == 0 and output.exists()
    if not ok:
        output.unlink(missing_ok=True)
    return ok


def finish(parts, name, quality, folder, progress):
    """Make "name.ext" in folder. Returns (files, note); downloads are never thrown away."""
    info = {p: probe(p) for p in parts}
    seconds = max((i[2] for i in info.values()), default=0)
    video = next((p for p in parts if info[p][0]), None)
    audio = next((p for p in parts if info[p][1] and p != video), None)
    if quality == "audio":
        source = audio or next((p for p in parts if info[p][1]), None)
        if source:
            if source.suffix == ".mp3":
                return [keep(source, folder, name)], ""
            out = free(folder, name, ".mp3")
            if ffmpeg(["-i", str(source), "-vn", "-c:a", "libmp3lame", "-q:a", "2"],
                      out, seconds, progress):
                return [out], ""
    elif video:
        if not audio and video.suffix == ".mp4" and not is_transport_stream(video):
            return [keep(video, folder, name)], ""
        args = ["-i", str(video)]
        if audio:
            args += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0"]
        # Copying is fast and lossless. MKV accepts codecs that MP4 does not.
        for ext, extra in ((".mp4", ["-movflags", "+faststart"]), (".mkv", [])):
            out = free(folder, name, ext)
            if ffmpeg([*args, "-c", "copy", *extra], out, seconds, progress):
                return [out], ""
    kept = [keep(p, folder, name) for p in parts]
    return kept, " (could not convert, so the downloaded file was kept as it is)"


def is_transport_stream(path):
    with open(path, "rb") as f:
        return f.read(1) == b"G"  # MPEG-TS saved under an .mp4 name


def free(folder, name, ext):
    """A path that does not overwrite an earlier download."""
    path, n = folder / f"{name}{ext}", 1
    while path.exists():
        n += 1
        path = folder / f"{name} ({n}){ext}"
    return path


def keep(source, folder, name):
    target = free(folder, name, source.suffix)
    shutil.move(source, target)
    return target
