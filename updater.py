"""Checks GitHub for a newer release and installs it."""
import ctypes
import json
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

VERSION = "2.10"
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
    """Download the new installer and run it without any questions."""
    url = latest()["setup"]
    if not url.startswith("https://github.com/Agally2023/"):
        raise RuntimeError("The latest release has no installer yet.")
    path = os.path.join(tempfile.mkdtemp(), "TornadoStream-Setup.exe")
    urllib.request.urlretrieve(url, path, lambda blocks, size, total:
                               progress(min(100, blocks * size * 100 / total) if total > 0 else 0))
    # The installer closes this program, replaces it and starts it again.
    os.startfile(path, "open", "/SILENT /SUPPRESSMSGBOXES /NORESTART")


def extension_version(folder):
    """The version of a Tornado Stream extension folder, or "" if it is not one."""
    try:
        manifest = json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))
        return manifest["version"] if manifest.get("name") == "Tornado Stream" else ""
    except (OSError, ValueError, KeyError, AttributeError):
        return ""


def user_folders():
    """Where people unzip things. Documents is asked for, as OneDrive may move it."""
    home = Path.home()
    folders = [home / "Documents", home / "Desktop", home / "Downloads"]
    if os.name == "nt":
        for number in (5, 16):  # Documents, Desktop
            path = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, number, None, 0, path) == 0:
                folders.append(Path(path.value))
    return {f for f in folders if f.is_dir()}


def sync_extension(bundled, folders=None):
    """Bring the user's unzipped copies of the extension up to the app's version."""
    version = extension_version(bundled)
    if not version:
        return []
    updated = []
    for folder in folders or user_folders():
        for pattern in ("manifest.json", "*/manifest.json", "*/*/manifest.json"):
            for manifest in folder.glob(pattern):
                copy = manifest.parent
                old = extension_version(copy)
                # A source checkout has .git above it; leave that alone.
                if old and numbers(old) < numbers(version) and not (copy.parent / ".git").exists():
                    try:
                        shutil.copytree(bundled, copy, dirs_exist_ok=True)
                        updated.append(copy)
                    except OSError as e:
                        print("Could not update", copy, e)
    return updated
