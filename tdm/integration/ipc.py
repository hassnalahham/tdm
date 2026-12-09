"""Local IPC: an HTTP server on 127.0.0.1 inside the running app.

* The native messaging host (and a second ``tdm`` instance) call ``POST /api`` with the
  random token from ``ipc.json`` in the data folder.
* The browser extension may call ``POST /ext`` directly as a fallback when the native host is
  not installed. Only requests whose ``Origin`` is a browser extension are accepted there, so
  web pages cannot trigger downloads.

Messages are JSON objects with an ``action``: ``ping``, ``show``, ``add``, ``add_batch``.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import urllib.error
import urllib.request
from typing import Awaitable, Callable

from aiohttp import web

from tdm import __version__
from tdm.paths import ipc_file

log = logging.getLogger(__name__)

DEFAULT_PORT = 47321
EXTENSION_ORIGINS = ("chrome-extension://", "moz-extension://", "extension://")
Handler = Callable[[dict], Awaitable[dict] | dict]


class IpcServer:
    def __init__(self, handler: Handler, port: int = DEFAULT_PORT) -> None:
        self.handler = handler
        self.port = port
        self.token = secrets.token_urlsafe(24)
        self._runner: web.AppRunner | None = None

    async def start(self) -> int:
        app = web.Application(client_max_size=4 * 1024 * 1024)
        app.router.add_post("/api", self._api)
        app.router.add_post("/ext", self._ext)
        app.router.add_route("OPTIONS", "/ext", self._preflight)
        app.router.add_get("/ping", self._ping)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        for port in (self.port, 0):
            try:
                site = web.TCPSite(self._runner, "127.0.0.1", port)
                await site.start()
                self.port = site._server.sockets[0].getsockname()[1]
                break
            except OSError:
                if port == 0:
                    raise
                log.warning("IPC port %s busy, using a random port", port)
        write_ipc_info(self.port, self.token)
        log.info("IPC listening on 127.0.0.1:%s", self.port)
        return self.port

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
        try:
            info = read_ipc_info()
            if info and info.get("pid") == os.getpid():
                ipc_file().unlink(missing_ok=True)
        except OSError:
            pass

    async def _dispatch(self, msg: dict) -> dict:
        try:
            result = self.handler(msg)
            if hasattr(result, "__await__"):
                result = await result
            return result or {"ok": True}
        except Exception as e:  # never let a bad message kill the server
            log.exception("IPC handler failed")
            return {"ok": False, "error": str(e)}

    async def _api(self, request: web.Request) -> web.Response:
        if request.headers.get("X-TDM-Token") != self.token:
            return web.json_response({"ok": False, "error": "bad token"}, status=403)
        msg = await _read_json(request)
        if msg is None:
            return web.json_response({"ok": False, "error": "bad json"}, status=400)
        return web.json_response(await self._dispatch(msg))

    def _cors(self, origin: str) -> dict:
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        }

    async def _preflight(self, request: web.Request) -> web.Response:
        origin = request.headers.get("Origin", "")
        if not origin.startswith(EXTENSION_ORIGINS):
            return web.Response(status=403)
        return web.Response(status=204, headers=self._cors(origin))

    async def _ext(self, request: web.Request) -> web.Response:
        origin = request.headers.get("Origin", "")
        if not origin.startswith(EXTENSION_ORIGINS):
            return web.json_response({"ok": False, "error": "forbidden"}, status=403)
        msg = await _read_json(request)
        if msg is None:
            return web.json_response({"ok": False, "error": "bad json"}, status=400, headers=self._cors(origin))
        msg["_via"] = "extension"
        return web.json_response(await self._dispatch(msg), headers=self._cors(origin))

    async def _ping(self, request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "app": "TDM", "version": __version__})


async def _read_json(request: web.Request) -> dict | None:
    try:
        msg = await request.json()
    except (ValueError, UnicodeDecodeError):
        return None
    return msg if isinstance(msg, dict) else None


def write_ipc_info(port: int, token: str) -> None:
    path = ipc_file()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"port": port, "token": token, "pid": os.getpid()}), encoding="utf-8")
    os.replace(tmp, path)


def read_ipc_info() -> dict | None:
    try:
        return json.loads(ipc_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def send_message(msg: dict, timeout: float = 5.0) -> dict:
    """Send a message to the running app. Raises ``ConnectionError`` if it is not running."""
    info = read_ipc_info()
    if not info:
        raise ConnectionError("TDM is not running")
    req = urllib.request.Request(
        f"http://127.0.0.1:{info['port']}/api",
        data=json.dumps(msg).encode(),
        headers={"Content-Type": "application/json", "X-TDM-Token": info["token"]},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never via a proxy
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise ConnectionError(f"TDM refused the message ({e.code})") from e
    except (urllib.error.URLError, OSError) as e:
        raise ConnectionError("TDM is not running") from e
