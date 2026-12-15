"""What each quality of a video would really weigh, measured before anything is downloaded."""
import copy
from concurrent.futures import ThreadPoolExecutor

import yt_dlp

import convert
import sizing

QUALITIES = [("best", "Best quality"), ("1080", "Up to 1080p"), ("720", "Up to 720p"), ("480", "Up to 480p")]
GOOD = 1_500_000_000  # a size most people are happy to keep; above it a smaller choice is suggested
SAMPLE = 12  # pieces measured per stream: quick, and still within a few percent


class Live(Exception):
    pass


def select(ydl, info, height):
    """The streams that would be downloaded for "up to <height>" (the best when None)."""
    ydl.params["format"] = "bv*+ba/b"
    ydl.params["format_sort"] = [f"res:{height}"] if height else []
    chosen = ydl.process_video_result(copy.deepcopy(info), download=False)
    return chosen.get("requested_formats") or [chosen]


def one_source(options):
    """(measured choices, duration, title) for one way of reaching the video."""
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(options["url"], download=False)
        if "entries" in info:
            info = next(iter(info["entries"]), None)
            if not info:
                raise RuntimeError("No video was found on this page.")
        if info.get("is_live"):
            raise Live("This is a live broadcast. Download it after it has ended.")
        duration = info.get("duration")
        picks = [(key, label, None if key == "best" else int(key), select(ydl, info, None if key == "best" else int(key)))
                 for key, label in QUALITIES]
        smaller = [(key, convert.SMALLER[key][0], select(ydl, info, convert.SMALLER[key][0])) for key in convert.SMALLER]
        # Each different stream is measured once, even when several choices use it.
        streams = {}
        for _, _, _, chosen in picks:
            for f in chosen:
                streams.setdefault(f["format_id"], f)
        for _, _, chosen in smaller:
            for f in chosen:
                streams.setdefault(f["format_id"], f)
        with ThreadPoolExecutor(4) as pool:
            measured = dict(zip(streams, pool.map(
                lambda f: sizing.format_size(ydl, f, duration, SAMPLE), streams.values())))
    return picks, smaller, measured, duration, info.get("title") or ""


def build(attempts, free):
    """attempts: [(url, options)]. Returns what the window or extension should offer."""
    error = None
    for url, options in attempts:
        try:
            picks, smaller, measured, duration, title = one_source(dict(options, url=url))
            break
        except Live as e:
            return {"error": str(e)}
        except Exception as e:
            error = error or e
    else:
        raise error or RuntimeError("The video could not be read.")

    def total(chosen):
        return sum(measured[f["format_id"]][0] for f in chosen)

    def exact(chosen):
        return all(measured[f["format_id"]][1] and measured[f["format_id"]][0] for f in chosen)

    choices, seen = [], set()
    for key, label, height, chosen in picks:
        ids = tuple(f["format_id"] for f in chosen)
        if ids in seen:
            continue  # the same picture as a choice above, so do not list it twice
        seen.add(ids)
        pixels = max((f.get("height") or 0 for f in chosen), default=0)
        size = total(chosen)
        choices.append({"quality": key, "label": f"{label}, {pixels}p" if key == "best" and pixels else label,
                        "height": pixels, "bytes": size, "exact": exact(chosen), "download": True,
                        "fits": not size or free >= convert.space_needed(chosen, size, key)})
    real = [c for c in choices if c["bytes"]]
    if len(real) > 1 and real[0]["bytes"] > GOOD:
        pick = next((c for c in real if c["bytes"] <= GOOD), real[-1])
        pick["recommended"] = True
    for key, height, chosen in smaller:
        source = total(chosen)
        final = convert.smaller_size(key, duration, source)
        if final:  # otherwise the video is already that small
            labels = {"compact": "Smaller file", "small": "Small file", "smallest": "Smallest file"}
            choices.append({"quality": key, "label": f"{labels[key]}, {height}p (converted)", "height": height,
                            "bytes": final, "exact": False, "download": False, "source": source,
                            "fits": free >= convert.space_needed(chosen, source, key, final)})
    return {"title": title, "duration": duration, "free": free, "choices": choices}
