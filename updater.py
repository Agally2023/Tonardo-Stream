"""Checks GitHub for a newer release and installs it."""
import json
import os
import sys
import tempfile
import urllib.request

VERSION = "2.4"
RELEASES = "https://github.com/Agally2023/Tonardo-Stream/releases/latest"
API = "https://api.github.com/repos/Agally2023/Tonardo-Stream/releases/latest"
CAN_INSTALL = os.name == "nt" and getattr(sys, "frozen", False)


def numbers(version):
    return tuple(int(n) for n in version.lstrip("v").split(".") if n.isdigit())


def latest():
    with urllib.request.urlopen(API, timeout=15) as r:
        release = json.load(r)
    setup = next((a["browser_download_url"] for a in release.get("assets", [])
                  if a["name"] == "TornadoStream-Setup.exe"), "")
    version = release["tag_name"].lstrip("v")
    return {"current": VERSION, "latest": version, "newer": numbers(version) > numbers(VERSION),
            "setup": setup, "page": RELEASES, "install": CAN_INSTALL and bool(setup)}


def install(progress):
    """Download the new installer and open it."""
    url = latest()["setup"]
    if not url.startswith("https://github.com/Agally2023/"):
        raise RuntimeError("The latest release has no installer yet.")
    path = os.path.join(tempfile.mkdtemp(), "TornadoStream-Setup.exe")
    urllib.request.urlretrieve(url, path, lambda blocks, size, total:
                               progress(min(100, blocks * size * 100 / total) if total > 0 else 0))
    os.startfile(path)
