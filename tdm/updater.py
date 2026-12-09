"""Self-update from GitHub Releases.

A release is a git tag such as ``v1.2.0`` with an Inno Setup installer attached
(``TDM-Setup-1.2.0.exe``), published by .github/workflows/release.yml.  The app
asks the GitHub API for the latest release, downloads the installer, checks its
SHA-256 and runs it silently after TDM has quit; the installer starts TDM again.

Private repositories need a GitHub access token with read access to the repo's
contents; it is kept in the OS keyring, never in the settings database.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import aiohttp

from tdm import __version__

log = logging.getLogger(__name__)

API = "https://api.github.com"
DEFAULT_REPO = "hassnalahham/tdm"
TOKEN_SCOPE = "github-update"
TOKEN_USER = "token"
INSTALLER_RE = re.compile(r"^TDM-Setup-.*\.exe$", re.IGNORECASE)
SUMS_RE = re.compile(r"^SHA256SUMS(\.txt)?$", re.IGNORECASE)


class UpdateError(Exception):
    pass


@dataclass
class Release:
    version: str
    tag: str
    notes: str
    page_url: str
    asset_name: str
    download_url: str  # public browser_download_url
    api_url: str  # asset API url (works with a token, also for private repos)
    size: int
    sha256: str | None


def parse_version(text: str) -> tuple:
    """'v1.10.2' -> (1, 10, 2, 1); a pre-release ('1.2.0-beta') sorts before the final release."""
    text = text.strip().lstrip("vV")
    main, _, pre = text.partition("-")
    nums = []
    for part in main.split("."):
        m = re.match(r"\d+", part)
        nums.append(int(m.group()) if m else 0)
    while len(nums) < 3:
        nums.append(0)
    return (*nums, 0 if pre else 1)


def is_newer(latest: str, current: str = __version__) -> bool:
    return parse_version(latest) > parse_version(current)


def can_self_install() -> bool:
    """Only the installed (PyInstaller) build on Windows can replace itself."""
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


def get_token() -> str | None:
    from tdm.storage import credentials

    return credentials.get_password(TOKEN_SCOPE, TOKEN_USER) or None


def set_token(token: str) -> None:
    from tdm.storage import credentials

    if token:
        credentials.set_password(TOKEN_SCOPE, TOKEN_USER, token)
    else:
        credentials.delete_password(TOKEN_SCOPE, TOKEN_USER)


def _headers(token: str | None, accept: str = "application/vnd.github+json") -> dict:
    h = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


async def latest_release(session: aiohttp.ClientSession, repo: str, token: str | None = None,
                         api: str = API) -> Release | None:
    """The newest published (non-draft, non-prerelease) release, or None if the repo has none."""
    repo = repo.strip().strip("/")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise UpdateError(f"Not a GitHub repository name: {repo!r} (expected owner/name)")
    url = f"{api}/repos/{repo}/releases/latest"
    async with session.get(url, headers=_headers(token), timeout=aiohttp.ClientTimeout(total=20)) as r:
        if r.status == 404:
            if token:
                return None
            raise UpdateError("No release found. If the repository is private, add an access token in "
                              "Options > Updates.")
        if r.status in (401, 403):
            raise UpdateError(f"GitHub refused the request ({r.status}). Check the access token.")
        if r.status != 200:
            raise UpdateError(f"GitHub answered {r.status}")
        data = await r.json()

    tag = data.get("tag_name") or ""
    assets = data.get("assets") or []
    installer = next((a for a in assets if INSTALLER_RE.match(a.get("name", ""))), None)
    if installer is None:
        raise UpdateError(f"Release {tag} has no TDM-Setup-*.exe installer attached")
    sha = None
    digest = installer.get("digest") or ""
    if digest.startswith("sha256:"):
        sha = digest.split(":", 1)[1].lower()
    if sha is None:
        sums = next((a for a in assets if SUMS_RE.match(a.get("name", ""))), None)
        if sums is not None:
            sha = await _sha_from_sums(session, sums, installer["name"], token)
    return Release(
        version=tag.lstrip("vV"),
        tag=tag,
        notes=data.get("body") or "",
        page_url=data.get("html_url") or "",
        asset_name=installer["name"],
        download_url=installer.get("browser_download_url") or "",
        api_url=installer.get("url") or "",
        size=int(installer.get("size") or 0),
        sha256=sha,
    )


async def _sha_from_sums(session, asset: dict, name: str, token: str | None) -> str | None:
    text = (await _fetch_asset(session, asset.get("browser_download_url"), asset.get("url"), token)).decode(
        "utf-8", "replace")
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == name:
            return parts[0].lower()
    return None


def _asset_request(download_url: str, api_url: str, token: str | None) -> tuple[str, dict]:
    # With a token use the API url: it also works for private repositories and
    # redirects to storage; aiohttp drops the Authorization header on that hop.
    if token and api_url:
        return api_url, _headers(token, "application/octet-stream")
    return download_url, {"Accept": "application/octet-stream"}


async def _fetch_asset(session, download_url, api_url, token) -> bytes:
    url, headers = _asset_request(download_url, api_url, token)
    async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=60)) as r:
        if r.status != 200:
            raise UpdateError(f"Download failed ({r.status})")
        return await r.read()


def update_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "TDM-update"
    d.mkdir(parents=True, exist_ok=True)
    return d


async def download_installer(session: aiohttp.ClientSession, release: Release, token: str | None = None,
                             dest_dir: Path | None = None,
                             progress: Callable[[int, int], None] | None = None) -> Path:
    """Download the installer and verify its size and SHA-256. Returns its path."""
    dest_dir = dest_dir or update_dir()
    target = dest_dir / release.asset_name
    if target.exists() and release.sha256 and _sha256(target) == release.sha256:
        return target  # already downloaded
    part = target.with_suffix(target.suffix + ".part")
    url, headers = _asset_request(release.download_url, release.api_url, token)
    h = hashlib.sha256()
    done = 0
    async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=None, sock_read=60)) as r:
        if r.status != 200:
            raise UpdateError(f"Installer download failed ({r.status})")
        total = release.size or int(r.headers.get("Content-Length") or 0)
        with open(part, "wb") as f:
            async for chunk in r.content.iter_chunked(256 * 1024):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    if release.size and done != release.size:
        part.unlink(missing_ok=True)
        raise UpdateError(f"Installer is incomplete ({done} of {release.size} bytes)")
    if release.sha256 and h.hexdigest() != release.sha256:
        part.unlink(missing_ok=True)
        raise UpdateError("Installer checksum does not match; the download was discarded")
    os.replace(part, target)
    return target


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def installer_command(installer: Path, wait_pid: int) -> list[str]:
    """A hidden PowerShell that waits for TDM to exit, then runs the installer silently.

    The installer's [Run] section starts TDM again after a silent install.
    """
    args = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /UPDATE=1"
    log_file = update_dir() / "install.log"
    ps = (
        f"Wait-Process -Id {int(wait_pid)} -Timeout 120 -ErrorAction SilentlyContinue; "
        f"Start-Process -FilePath {_ps_quote(str(installer))} "
        f"-ArgumentList {_ps_quote(args + ' /LOG=' + chr(34) + str(log_file) + chr(34))}"
    )
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps]


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def launch_installer(installer: Path) -> None:
    """Start the silent install; the caller must quit TDM right after."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
    subprocess.Popen(installer_command(installer, os.getpid()), creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log.info("update: installer %s scheduled", installer)
