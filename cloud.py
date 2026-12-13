"""Supabase sign-in and download history, using only the standard library.

Set the project in config.json (see config.example.json). Without it the app
runs with no accounts. Use only the publishable key, never a secret key.
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# In the Windows build, config.json sits beside the .exe.
CONFIG = Path(sys.executable if getattr(sys, "frozen", False) else __file__).with_name("config.json")
SESSION = Path.home() / ".tornado_stream_session.json"
LOCK = threading.Lock()


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


_config = read(CONFIG)
URL = os.environ.get("SUPABASE_URL", _config.get("url", "")).rstrip("/")
KEY = os.environ.get("SUPABASE_KEY", _config.get("key", ""))
ENABLED = bool(URL and KEY)
session = read(SESSION) if ENABLED else {}


def call(path, body=None, token=None):
    headers = {"apikey": KEY, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None if body is None else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + path, data, headers), timeout=15) as r:
            return json.loads(r.read() or "null")
    except urllib.error.HTTPError as e:
        try:
            info = json.loads(e.read())
        except ValueError:
            info = {}
        raise RuntimeError(info.get("msg") or info.get("error_description")
                           or info.get("message") or f"Error {e.code}")
    except OSError:
        raise RuntimeError("Cannot reach Supabase. Check your internet connection.")


def save(data):
    session.clear()
    session.update(access=data["access_token"], refresh=data["refresh_token"],
                   expires=time.time() + data.get("expires_in", 3600),
                   email=data.get("user", {}).get("email", ""))
    SESSION.touch(mode=0o600)
    SESSION.write_text(json.dumps(session))


def sign_up(email, password):
    data = call("/auth/v1/signup", {"email": email, "password": password})
    if "access_token" not in data:
        return "Check your email to confirm your account, then sign in."
    save(data)
    return ""


def sign_in(email, password):
    save(call("/auth/v1/token?grant_type=password", {"email": email, "password": password}))


def sign_out():
    session.clear()
    SESSION.unlink(missing_ok=True)


def token():
    with LOCK:  # a refresh token can be used only once
        if session and session["expires"] < time.time() + 60:
            save(call("/auth/v1/token?grant_type=refresh_token",
                      {"refresh_token": session["refresh"]}))
        return session.get("access")


def add(url, title, quality):
    call("/rest/v1/tornado_downloads",
         {"url": url[:2000], "title": title[:500], "quality": quality}, token())


def history():
    return call("/rest/v1/tornado_downloads?select=title,url,quality,created_at"
                "&order=created_at.desc&limit=20", token=token())
