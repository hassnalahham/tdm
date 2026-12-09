import hashlib
import io
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import aiohttp
import pytest

from tdm.integration.clipboard import is_download_url
from tdm.integration.host import read_message, write_message
from tdm.integration.ipc import IpcServer, read_ipc_info

ROOT = Path(__file__).resolve().parents[1]


def test_native_message_framing():
    buf = io.BytesIO()
    write_message(buf, {"action": "add", "url": "https://x/ü.zip"})
    buf.seek(0)
    assert read_message(buf) == {"action": "add", "url": "https://x/ü.zip"}
    assert read_message(buf) is None


def test_clipboard_url_detection():
    exts = {"zip", "mp4"}
    assert is_download_url("https://a.com/f/file.zip", exts) == "https://a.com/f/file.zip"
    assert is_download_url("https://a.com/page.html", exts) is None
    assert is_download_url("see https://a.com/file.zip now", exts) is None


async def test_ipc_token_and_extension_origin(tdm_home):
    received = []
    srv = IpcServer(lambda m: received.append(m) or {"ok": True}, port=0)
    port = await srv.start()
    info = read_ipc_info()
    assert info["port"] == port and info["pid"] == os.getpid()
    base = f"http://127.0.0.1:{port}"
    async with aiohttp.ClientSession() as s:
        async with s.post(f"{base}/api", json={"action": "ping"}) as r:
            assert r.status == 403
        async with s.post(f"{base}/api", json={"action": "add", "url": "u"},
                          headers={"X-TDM-Token": info["token"]}) as r:
            assert (await r.json())["ok"]
        async with s.post(f"{base}/ext", json={"action": "add", "url": "v"},
                          headers={"Origin": "https://evil.example"}) as r:
            assert r.status == 403
        async with s.post(f"{base}/ext", json={"action": "add", "url": "w"},
                          headers={"Origin": "chrome-extension://abcdef"}) as r:
            assert r.status == 200
    await srv.stop()
    assert [m["url"] for m in received] == ["u", "w"]
    assert not (tdm_home / "ipc.json").exists()


def test_cli_kill_and_resume(server, tmp_path):
    """Phase 1 'done when': kill the process mid-download, rerun, get a byte-identical file."""
    size = 3_000_000
    url = server.url("cli.bin", size=size, seed=99, rate=150_000)
    cmd = [sys.executable, "-m", "tdm", "get", url, "-c", "16", "-o", str(tmp_path)]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    part = tmp_path / "cli.bin.tdmpart"
    sidecar = tmp_path / "cli.bin.tdm"
    deadline = time.time() + 20
    while time.time() < deadline and not (sidecar.exists() and json.loads(sidecar.read_text() or "{}").get("segments")
                                          and sum(s["done"] for s in json.loads(sidecar.read_text())["segments"]) > 200_000):
        time.sleep(0.2)
    proc.kill()  # hard kill, no chance to save
    proc.wait()
    assert part.exists() and sidecar.exists()
    out = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    data = (tmp_path / "cli.bin").read_bytes()
    assert hashlib.sha256(data).hexdigest() == server.sha256(size, 99)
