"""Finds, downloads and starts new versions published on GitHub."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from version import VERSION

REPO = "bennchann/floating-lyrics"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
SETUP = "FloatingLyrics-Setup.exe"


def number(version):
    """'v1.10.2' -> (1, 10, 2)"""
    if not re.fullmatch(r"v?\d+(\.\d+)*", version):
        raise ValueError(f"not a version: {version!r}")
    return tuple(int(n) for n in version.lstrip("v").split("."))


def newer(release, current=VERSION):
    """-> {'version', 'url', 'sha256'} if this release is an update, else None."""
    tag = release["tag_name"]
    if number(tag) <= number(current):
        return None
    for asset in release["assets"]:
        kind, _, digest = (asset.get("digest") or "").partition(":")
        if (asset["name"] == SETUP and kind == "sha256" and digest
                and asset["browser_download_url"].startswith(DOWNLOADS)):
            return {"version": tag.lstrip("v"), "url": asset["browser_download_url"],
                    "sha256": digest.lower()}
    return None  # still being uploaded


def _open(url):
    req = urllib.request.Request(url, headers={"User-Agent": f"FloatingLyrics/{VERSION}"})
    return urllib.request.urlopen(req, timeout=30)


def check():
    try:
        with _open(LATEST) as r:
            return newer(json.load(r))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None  # nothing published
        raise


def download(update, folder=None, opener=_open):
    """Fetch the installer, and keep it only if it is exactly the published file."""
    path = Path(folder or tempfile.mkdtemp(prefix="FloatingLyrics-")) / SETUP
    digest = hashlib.sha256()
    with opener(update["url"]) as r, open(path, "wb") as f:
        while chunk := r.read(1 << 18):
            digest.update(chunk)
            f.write(chunk)
    if digest.hexdigest() != update["sha256"]:
        path.unlink()
        raise ValueError("the download was damaged")
    return path


def run_installer(path):
    # PyInstaller's own variables must not leak into the new copy.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                     env=env, close_fds=True)


class Updater(QObject):
    """Runs the network work in the background and reports back by signal."""
    checked = Signal(object, str)  # update or None, error text
    downloaded = Signal(object, str)  # path or None, error text

    def _run(self, signal, work):
        def go():
            try:
                signal.emit(work(), "")
            except Exception as e:
                signal.emit(None, str(e) or type(e).__name__)
        threading.Thread(target=go, daemon=True).start()

    def check(self):
        self._run(self.checked, check)

    def download(self, update):
        self._run(self.downloaded, lambda: download(update))
