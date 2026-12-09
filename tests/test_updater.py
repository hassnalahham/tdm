"""Self-update: GitHub release lookup, installer download and verification."""

from __future__ import annotations

import hashlib
import subprocess
import sys

import aiohttp
import pytest
from aiohttp import web

from tdm import updater

INSTALLER = b"MZ fake installer " * 5000
SHA = hashlib.sha256(INSTALLER).hexdigest()


def test_version_compare():
    assert updater.is_newer("v1.0.1", "1.0.0")
    assert updater.is_newer("1.10.0", "1.9.9")
    assert updater.is_newer("2.0", "1.99.99")
    assert not updater.is_newer("v1.0.0", "1.0.0")
    assert not updater.is_newer("1.0.0", "1.0.1")
    assert updater.is_newer("1.1.0", "1.1.0-beta.2")
    assert not updater.is_newer("1.1.0-beta.1", "1.1.0")


@pytest.fixture
async def github(tmp_path):
    """A fake GitHub API + asset host. ``state`` controls what it serves."""
    state = {"digest": True, "sums": False, "body": INSTALLER, "status": 200, "auth": [], "assets": True}

    async def latest(request):
        state["auth"].append(request.headers.get("Authorization"))
        if state["status"] != 200:
            return web.json_response({"message": "x"}, status=state["status"])
        base = str(request.url.origin())
        assets = []
        if state["assets"]:
            a = {"name": "TDM-Setup-9.1.0.exe", "size": len(INSTALLER), "url": f"{base}/api-asset/1",
                 "browser_download_url": f"{base}/dl/TDM-Setup-9.1.0.exe"}
            if state["digest"]:
                a["digest"] = f"sha256:{SHA}"
            assets.append(a)
            if state["sums"]:
                assets.append({"name": "SHA256SUMS.txt", "size": 10, "url": f"{base}/api-asset/2",
                               "browser_download_url": f"{base}/dl/SHA256SUMS.txt"})
        return web.json_response({"tag_name": "v9.1.0", "body": "Faster downloads", "html_url": f"{base}/rel",
                                  "assets": assets})

    async def dl(request):
        if request.match_info["name"] == "SHA256SUMS.txt":
            return web.Response(text=f"{SHA}  TDM-Setup-9.1.0.exe\n")
        return web.Response(body=state["body"])

    async def api_asset(request):
        state["auth"].append(request.headers.get("Authorization"))
        assert request.headers["Accept"] == "application/octet-stream"
        raise web.HTTPFound("/dl/TDM-Setup-9.1.0.exe")

    app = web.Application()
    app.router.add_get("/repos/{owner}/{repo}/releases/latest", latest)
    app.router.add_get("/dl/{name}", dl)
    app.router.add_get("/api-asset/{id}", api_asset)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    state["api"] = f"http://127.0.0.1:{port}"
    yield state
    await runner.cleanup()


async def test_latest_release_and_download(github, tmp_path):
    async with aiohttp.ClientSession() as s:
        rel = await updater.latest_release(s, "me/tdm", api=github["api"])
        assert rel.version == "9.1.0" and rel.sha256 == SHA and rel.notes == "Faster downloads"
        assert updater.is_newer(rel.version)
        seen = []
        path = await updater.download_installer(s, rel, dest_dir=tmp_path, progress=lambda d, t: seen.append(d))
    assert path.read_bytes() == INSTALLER
    assert seen[-1] == len(INSTALLER)
    assert github["auth"] == [None]


async def test_checksum_from_sums_file(github, tmp_path):
    github["digest"], github["sums"] = False, True
    async with aiohttp.ClientSession() as s:
        rel = await updater.latest_release(s, "me/tdm", api=github["api"])
    assert rel.sha256 == SHA


async def test_bad_checksum_is_rejected(github, tmp_path):
    github["body"] = INSTALLER[:-1] + b"X"
    out = tmp_path / "upd"
    out.mkdir()
    async with aiohttp.ClientSession() as s:
        rel = await updater.latest_release(s, "me/tdm", api=github["api"])
        with pytest.raises(updater.UpdateError, match="checksum"):
            await updater.download_installer(s, rel, dest_dir=out)
    assert not list(out.iterdir())


async def test_token_uses_api_asset_url(github, tmp_path):
    async with aiohttp.ClientSession() as s:
        rel = await updater.latest_release(s, "me/tdm", token="secret", api=github["api"])
        path = await updater.download_installer(s, rel, token="secret", dest_dir=tmp_path)
    assert path.read_bytes() == INSTALLER
    assert github["auth"] == ["Bearer secret", "Bearer secret"]


async def test_errors(github):
    async with aiohttp.ClientSession() as s:
        with pytest.raises(updater.UpdateError, match="owner/name"):
            await updater.latest_release(s, "not a repo", api=github["api"])
        github["status"] = 404
        with pytest.raises(updater.UpdateError, match="private"):
            await updater.latest_release(s, "me/tdm", api=github["api"])
        assert await updater.latest_release(s, "me/tdm", token="t", api=github["api"]) is None
        github["status"] = 401
        with pytest.raises(updater.UpdateError, match="token"):
            await updater.latest_release(s, "me/tdm", api=github["api"])
        github["status"], github["assets"] = 200, False
        with pytest.raises(updater.UpdateError, match="installer"):
            await updater.latest_release(s, "me/tdm", api=github["api"])


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell")
def test_installer_command_waits_for_pid(tmp_path):
    marker = tmp_path / "ran.txt"
    fake = tmp_path / "it's setup.cmd"  # quote in the path on purpose
    fake.write_text(f'@echo %* > "{marker}"\n')
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    cmd = updater.installer_command(fake, child.pid)
    cmd[-1] = cmd[-1].replace("Start-Process", "Start-Process -Wait")
    subprocess.run(cmd, check=True, timeout=60)
    assert child.poll() is not None, "installer started before TDM exited"
    args = marker.read_text()
    assert "/VERYSILENT" in args and "/UPDATE=1" in args
