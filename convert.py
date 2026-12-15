"""Stage 2: turns the downloaded parts into the finished file, reporting progress."""
import re
import shutil
import subprocess
import time as clock
from pathlib import Path

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flashes on Windows
# Choices that make the file smaller: (most lines of picture, video kbit/s, audio kbit/s).
SMALLER = {"compact": (1080, 2500, 128), "small": (720, 1200, 96), "smallest": (480, 600, 64)}


class Stopped(Exception):
    pass


def smaller_size(level, seconds, source_bytes):
    """About how big the smaller file will be, or 0 if shrinking would gain little."""
    _, video, audio = SMALLER[level]
    target = (video + audio) * 125 * (seconds or 0)
    return int(target) if target and source_bytes > target * 1.25 else 0


def space_needed(chosen, size, quality, final=0):
    """The most disk space a download needs at once, in bytes."""
    if quality == "audio":
        return int(size * 1.2)
    if quality in SMALLER and final:
        return int(size + final)  # the original parts and the smaller copy side by side
    # One plain mp4 file is only moved. Anything else is copied into a new file first.
    plain = (len(chosen) == 1 and chosen[0].get("ext") == "mp4" and not chosen[0].get("fragments")
             and not (chosen[0].get("protocol") or "").startswith(("m3u8", "http_dash")))
    return int(size * (1.05 if plain else 2))


def probe(path):
    """Return (has_video, has_audio, seconds) from ffmpeg's description of a file."""
    text = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path)], capture_output=True,
                          text=True, errors="replace", creationflags=HIDDEN).stderr
    time = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
    seconds = int(time[1]) * 3600 + int(time[2]) * 60 + float(time[3]) if time else 0
    video = any("Video:" in line and "attached pic" not in line for line in text.splitlines())
    return video, "Audio:" in text, seconds


def ffmpeg(args, output, seconds, progress, stopped=lambda: False):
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
        if stopped():
            raise Stopped("Stopped")
    return ok


def shrink(video, audio, level, output, seconds, progress, stopped=lambda: False):
    """Encode again at a lower bit rate. H.264 and AAC play on every phone and computer."""
    height, rate, sound = SMALLER[level]
    short = f"trunc(min({height},{{}})/2)*2"  # the shorter side, so tall videos work too
    scale = (f"scale='if(gt(iw,ih),-2,{short.format('iw')})':"
             f"'if(gt(iw,ih),{short.format('ih')},-2)'")
    args = ["-i", str(video)]
    if audio:
        args += ["-i", str(audio)]
    args += ["-map", "0:v:0", "-map", "1:a:0" if audio else "0:a:0?", "-vf", scale,
             "-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{rate}k",
             "-maxrate", f"{rate * 3 // 2}k", "-bufsize", f"{rate * 3}k", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", f"{sound}k", "-ac", "2", "-movflags", "+faststart"]
    return ffmpeg(args, output, seconds, progress, stopped)


def finish(parts, name, quality, folder, progress, stopped=lambda: False):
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
                      out, seconds, progress, stopped):
                return [out], ""
    elif video:
        why = ""
        if quality in SMALLER:
            size = sum(p.stat().st_size for p in (video, audio) if p)
            if smaller_size(quality, seconds, size) or not seconds:
                out = free(folder, name, ".mp4")
                if shrink(video, audio, quality, out, seconds, progress, stopped):
                    return [out], ""
                why = " (could not make it smaller, so the original was kept)"
            else:
                why = " (already small, so it was not encoded again)"
        if not audio and video.suffix == ".mp4" and not is_transport_stream(video):
            return [keep(video, folder, name)], why
        args = ["-i", str(video)]
        if audio:
            args += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0"]
        # Copying is fast and lossless. MKV accepts codecs that MP4 does not.
        for ext, extra in ((".mp4", ["-movflags", "+faststart"]), (".mkv", [])):
            out = free(folder, name, ext)
            if ffmpeg([*args, "-c", "copy", *extra], out, seconds, progress, stopped):
                return [out], why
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


def move(source, target):
    """Move a file. On Windows, a virus scanner or a sync program may hold a big new file for
    a while, so try again for a minute rather than failing after hours of downloading."""
    for attempt in range(30):
        try:
            shutil.move(source, target)
            return
        except PermissionError:
            if attempt == 29:
                raise
            clock.sleep(2)


def keep(source, folder, name):
    target = free(folder, name, source.suffix)
    move(source, target)
    return target
