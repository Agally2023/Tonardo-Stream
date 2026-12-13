"""Zips the extension for Chromium browsers and for Firefox.

Usage: python packaging/extensions.py <output folder>
"""
import json
import shutil
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
shutil.make_archive(out / "TornadoStream-extension", "zip", root / "extension")

firefox = root / "build" / "firefox"
shutil.rmtree(firefox, ignore_errors=True)
shutil.copytree(root / "extension", firefox)
manifest = json.loads((firefox / "manifest.json").read_text())
manifest["background"] = {"scripts": ["background.js"]}
# Without this, Firefox may upgrade the app's local http address to https.
manifest["content_security_policy"] = {"extension_pages": "script-src 'self'"}
manifest["browser_specific_settings"] = {"gecko": {
    "id": "tornado-stream@agally2023.github.io",
    "strict_min_version": "140.0",
    # Page links and titles leave the browser for the app on this computer.
    "data_collection_permissions": {"required": ["browsingActivity", "websiteContent", "authenticationInfo"]},
}}
(firefox / "manifest.json").write_text(json.dumps(manifest, indent=2))
shutil.make_archive(out / "TornadoStream-firefox", "zip", firefox)
