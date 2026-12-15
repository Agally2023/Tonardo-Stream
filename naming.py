"""Turn a web page title into the name of the video: "Watch Inception (2010) Online Free -
123Movies" becomes "Inception (2010)". The same rules are in Names.kt for the phone app."""
import html
import re

TAGS = (r"hd|full hd|1080p|720p|480p|2160p|4k|cam|hdcam|hdrip|webrip|web-dl|bluray|dvdrip|"
        r"hdtv|eng sub|english subtitles|with subtitles|subbed|dubbed")
SEPARATOR = re.compile(r"\s+(?:-|–|—|\||•|·|»|::)\s+|\s*\|\s*")
LEADING = re.compile(r"^(?:watch|download|stream|streaming|play|see)\s+", re.I)
TRAILING = re.compile(
    r"\s+(?:online|free|online free|free online|full movie|full episode|full movie online|"
    r"online streaming|streaming|download|watch online|in hd|" + TAGS + r")$", re.I)
BRACKETED = re.compile(r"\s*[\[(]\s*(?:" + TAGS + r")\s*[\])]", re.I)
SCENE_TAGS = re.compile(
    r"\b(?:2160p|1080p|720p|480p|bluray|brrip|webrip|web-dl|hdrip|hdtv|dvdrip|x264|x265|h264|"
    r"h265|hevc|aac|yify|yts|rarbg)\b.*$", re.I)
GENERIC = {"", "index", "master", "playlist", "video", "player", "watch", "stream", "embed",
           "movie", "movies", "films", "series", "tv", "untitled", "home", "loading", "main", "file", "download", "mp4", "hls"}
EXTENSION = re.compile(r"\.(?:mp4|mkv|webm|m4v|m3u8|mpd|avi|mov|ts)$", re.I)


def squash(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def site_words(host):
    labels = [x for x in (host or "").lower().split(".") if x and x != "www"]
    return [squash(x) for x in labels[:-1] if len(squash(x)) >= 3] or [squash(x) for x in labels]


def strip(segment):
    before = None
    while before != segment:
        before = segment
        segment = LEADING.sub("", BRACKETED.sub("", segment.strip(" .-_")))
        segment = TRAILING.sub("", segment)
    return segment.strip(" .-_")


def tidy(title, host=""):
    """The video's name from a page title, or "" when it only says something generic."""
    text = EXTENSION.sub("", html.unescape(title or "").strip())
    if " " not in text and (text.count(".") >= 2 or text.count("_") >= 2):
        text = SCENE_TAGS.sub("", re.sub(r"[._]+", " ", text))  # Movie.Name.2020.1080p.WEB
    words = site_words(host)
    kept = []
    for segment in SEPARATOR.split(text):
        segment = strip(segment)
        flat = squash(segment)
        if not flat or flat in GENERIC:
            continue
        # The site's own name, with at most a few words more ("123Movies Free Streaming").
        if any(w and w in flat and len(flat) <= len(w) + 8 for w in words):
            continue
        kept.append(segment)
    name = re.sub(r'[\\/:*?"<>|%\x00-\x1f]+', " ", kept[0] if kept else "")
    name = " ".join(name.split()).encode()[:80].decode(errors="ignore").strip(" .")
    flat = squash(name)
    if flat in GENERIC or len(flat) < 2 or re.fullmatch(r"[0-9a-f]{8,}", flat):
        return ""
    return name
