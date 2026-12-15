"""The download list, kept between runs so that unfinished downloads can be resumed."""
import json
import os
import shutil
import threading
import time
from pathlib import Path

# Cookies are deliberately left out: they are never written to the list.
KEEP = ("title", "page", "quality", "streams", "version", "log", "download", "convert", "done_bytes",
        "total_bytes", "final_bytes", "source", "exact", "message", "done", "state", "added", "tried", "file", "_headers",
        "_fallbacks", "_attempt")
LOCK = threading.Lock()


def path():
    return Path.home() / ".tornado_stream_downloads.json"


def save(jobs):
    with LOCK:
        records = {key: {k: job[k] for k in KEEP if k in job} for key, job in list(jobs.items())}
        temporary = path().with_suffix(".tmp")
        temporary.write_text(json.dumps(records), encoding="utf-8")
        os.replace(temporary, path())


def load():
    try:
        records = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    for job in records.values():
        job.update(_cancel=False, _procs=[], _cookies=[], _running=False, speed=0, left=None, parts="")
        if not job.get("done"):  # the program closed in the middle of it
            job.update(done=True, state="Stopped", message="Stopped")
    return records


def public(job_id, job):
    """What the windows are told about a download."""
    shown = {k: v for k, v in job.items() if not k.startswith("_")}
    shown["id"] = job_id
    shown["finish_at"] = time.time() + job["left"] if job.get("left") is not None else None
    return shown


def discard(folder):
    shutil.rmtree(folder, ignore_errors=True)


def bytes_in(folder):
    return sum(p.stat().st_size for p in Path(folder).rglob("*") if p.is_file())
