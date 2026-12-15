"""How big a download will be, and how long is left."""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin

from yt_dlp.networking import Request

SAMPLE = 60  # streams with more pieces than this are measured from a spread of them


def total_of(response):
    """The full size a server states for a file."""
    whole = (response.headers.get("Content-Range") or "").partition("/")[2]
    if whole.isdigit():
        return int(whole)
    length = response.headers.get("Content-Length") or ""
    return int(length) if response.status == 200 and length.isdigit() else 0


def ask(ydl, url, headers):
    """Ask a server for one file's size without downloading it."""
    for method, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        try:
            response = ydl.urlopen(Request(url, headers={**headers, **extra}, method=method))
            try:
                size = total_of(response)
            finally:
                response.close()
            if size:
                return size
        except Exception:  # some servers refuse one of the two ways
            continue
    return 0


def segments(playlist, base):
    """(address, seconds, bytes if the playlist states them) for each piece of an HLS playlist."""
    found, seconds, length = [], 0.0, 0
    for line in playlist.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF:"):
            seconds = float(line[8:].split(",")[0] or 0)
        elif line.startswith("#EXT-X-BYTERANGE:"):
            length = int(line.split(":")[1].split("@")[0])
        elif line and not line.startswith("#"):
            found.append((urljoin(base, line), seconds, length))
            seconds, length = 0.0, 0
    return found


def pieces_size(ydl, pieces, headers, sample=SAMPLE):
    """(bytes, exact) for a list of (address, seconds, known bytes)."""
    if not pieces:
        return 0, False
    if all(known for *_, known in pieces):
        return sum(known for *_, known in pieces), True
    step = max(1, len(pieces) / sample)
    chosen = [pieces[int(i * step)] for i in range(min(sample, len(pieces)))]
    with ThreadPoolExecutor(8) as pool:
        sizes = list(pool.map(lambda p: p[2] or ask(ydl, p[0], headers), chosen))
    measured = [(size, p[1]) for size, p in zip(sizes, chosen) if size]
    if len(measured) < len(chosen) / 2:
        return 0, False
    if len(measured) == len(pieces):
        return sum(size for size, _ in measured), True
    seconds = sum(s for _, s in measured)
    total_seconds = sum(p[1] for p in pieces)
    if seconds and total_seconds:  # by playing time, as pieces differ in length
        return int(sum(size for size, _ in measured) / seconds * total_seconds), False
    return int(sum(size for size, _ in measured) / len(measured) * len(pieces)), False


def format_size(ydl, f, duration, sample=SAMPLE):
    """(bytes, exact) for one chosen video or audio format."""
    headers = dict(f.get("http_headers") or {})
    protocol = f.get("protocol") or ""
    try:
        if f.get("fragments"):
            base = f.get("fragment_base_url") or f.get("url") or ""
            size = pieces_size(ydl, [(p.get("url") or urljoin(base, p.get("path", "")),
                                      p.get("duration") or 0, p.get("filesize") or 0)
                                     for p in f["fragments"]], headers, sample)
        elif protocol.startswith("m3u8"):
            response = ydl.urlopen(Request(f["url"], headers=headers))
            text = response.read(8_000_000).decode("utf-8", "replace")
            size = pieces_size(ydl, segments(text, response.url), headers, sample)
        else:
            exact = ask(ydl, f["url"], headers)
            size = exact, bool(exact)
    except Exception:
        size = 0, False
    if size[0]:
        return size
    # The site would not say, so use what it advertises, or bit rate times length.
    if f.get("filesize"):
        return int(f["filesize"]), True
    guess = f.get("filesize_approx") or (f.get("tbr") or 0) * 125 * (duration or 0)
    return int(guess), False


def measure(ydl, formats, duration):
    """Return ([bytes per format], all exact)."""
    results = [format_size(ydl, f, duration) for f in formats]
    return [size for size, _ in results], all(exact and size for size, exact in results)


def readable(size):
    for unit, step in (("GB", 1e9), ("MB", 1e6)):
        if size >= step:
            return f"{size / step:.2f} {unit}"
    return f"{size / 1e3:.0f} KB"


class Speed:
    """Average speed over the last 20 seconds, which holds steady enough to predict with."""

    def __init__(self):
        self.samples = []

    def update(self, got, total, now=None):
        """Return (bytes per second, seconds left or None)."""
        now = time.monotonic() if now is None else now
        if self.samples and got < self.samples[-1][1]:
            self.samples = []
        self.samples.append((now, got))
        while len(self.samples) > 2 and now - self.samples[1][0] >= 20:
            self.samples.pop(0)
        start, first = self.samples[0]
        if now - start < 1:
            return 0, None
        rate = (got - first) / (now - start)
        return int(rate), int((total - got) / rate) if rate > 0 and total > got else None
