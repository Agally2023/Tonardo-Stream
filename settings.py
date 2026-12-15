"""The few choices kept between runs, in ~/.tornado_stream_settings.json."""
import json
from pathlib import Path

PATH = Path.home() / ".tornado_stream_settings.json"
SIZES = ("best", "1080", "720", "480", "compact", "small", "smallest")
DEFAULT = {"quality": "small"}  # 720p: a film of two hours comes to about 1.2 GB instead of 5 to 9 GB


def load():
    try:
        saved = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    quality = saved.get("quality") if isinstance(saved, dict) else None
    return {"quality": quality if quality in SIZES else DEFAULT["quality"]}


def save(quality):
    if quality not in SIZES:
        raise ValueError("unknown size")
    PATH.write_text(json.dumps({"quality": quality}), encoding="utf-8")
