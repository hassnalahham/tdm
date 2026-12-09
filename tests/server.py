"""A local HTTP server with Range support and fault injection, run in a background thread.

Query parameters on ``/file/<name>``:
    size        file size in bytes (default 1 MiB)
    seed        content seed (default 1)
    ranges      1 = honour Range (default), 0 = always answer 200 with the whole file
    nolength    1 = no Content-Length on full responses (unknown size)
    fail_after  close the connection after sending this many bytes in one response (first N responses)
    fail_times  how many responses get cut by ``fail_after`` (default unlimited)
    rate        throttle to this many bytes per second per response
    expire_after  answer 403 after this many GET requests
    etag        ETag value (default derived from seed and size)
    cd          send Content-Disposition with this file name
"""

from __future__ import annotations

import asyncio
import hashlib
import random
import threading
from collections import defaultdict

from aiohttp import web


def make_content(size: int, seed: int) -> bytes:
    return random.Random(seed).randbytes(size)


class TestServer:
    def __init__(self) -> None:
        self._cache: dict[tuple[int, int], bytes] = {}
        self.gets: defaultdict[str, int] = defaultdict(int)
        self.failures: defaultdict[str, int] = defaultdict(int)
        self.range_requests = 0
        self.overrides: defaultdict[str, dict] = defaultdict(dict)  # per-name query overrides
        self.active: defaultdict[str, int] = defaultdict(int)  # open GET responses per name
        self.loop = asyncio.new_event_loop()
        self.port = 0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    # -------------------------------------------------------------- lifecycle
    def start(self) -> "TestServer":
        self._thread.start()
        self._ready.wait(10)
        return self

    def stop(self) -> None:
        async def _stop():
            await self._runner.cleanup()

        asyncio.run_coroutine_threadsafe(_stop(), self.loop).result(10)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(10)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        app = web.Application()
        app.router.add_route("*", "/file/{name}", self.handle_file)
        app.router.add_get("/redirect/{name}", self.handle_redirect)
        app.router.add_route("*", "/expired/{name}", self.handle_expired)
        self._runner = web.AppRunner(app)
        self.loop.run_until_complete(self._runner.setup())
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        self.loop.run_until_complete(site.start())
        self.port = site._server.sockets[0].getsockname()[1]
        self._ready.set()
        self.loop.run_forever()

    # ---------------------------------------------------------------- helpers
    def url(self, name: str = "file.bin", **params) -> str:
        q = "&".join(f"{k}={v}" for k, v in params.items())
        return f"http://127.0.0.1:{self.port}/file/{name}" + (f"?{q}" if q else "")

    def content(self, size: int = 1 << 20, seed: int = 1) -> bytes:
        key = (size, seed)
        if key not in self._cache:
            self._cache[key] = make_content(size, seed)
        return self._cache[key]

    def sha256(self, size: int = 1 << 20, seed: int = 1) -> str:
        return hashlib.sha256(self.content(size, seed)).hexdigest()

    # --------------------------------------------------------------- handlers
    async def handle_redirect(self, request: web.Request) -> web.Response:
        target = f"/file/{request.match_info['name']}?{request.query_string}"
        raise web.HTTPFound(target)

    async def handle_expired(self, request: web.Request) -> web.Response:
        return web.Response(status=403, text="Forbidden")

    async def handle_file(self, request: web.Request) -> web.StreamResponse:
        name = request.match_info["name"]
        q = {**request.query, **self.overrides[name]}
        size = int(q.get("size", 1 << 20))
        seed = int(q.get("seed", 1))
        ranges = q.get("ranges", "1") == "1"
        data = self.content(size, seed)
        etag = q.get("etag", f'"{seed}-{size}"')

        if request.method == "GET":
            self.gets[name] += 1
            expire_after = q.get("expire_after")
            if expire_after is not None and self.gets[name] > int(expire_after):
                return web.Response(status=403, text="expired")

        headers = {"ETag": etag, "Content-Type": "application/octet-stream"}
        if "cd" in q:
            headers["Content-Disposition"] = f'attachment; filename="{q["cd"]}"'
        if ranges:
            headers["Accept-Ranges"] = "bytes"

        start, end, status = 0, size - 1, 200
        rng = request.headers.get("Range")
        if rng and ranges and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a)
            end = min(int(b), size - 1) if b else size - 1
            if start >= size:
                return web.Response(status=416, headers={"Content-Range": f"bytes */{size}"})
            status = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            self.range_requests += 1

        max_conns = int(q["max_conns"]) if "max_conns" in q else 0
        if max_conns and request.method == "GET" and self.active[name] >= max_conns:
            return web.Response(status=503, text="too many connections")

        body = data[start : end + 1]
        resp = web.StreamResponse(status=status, headers=headers)
        if not (q.get("nolength") == "1" and status == 200):
            resp.content_length = len(body)
        await resp.prepare(request)
        if request.method == "HEAD":
            return resp

        fail_after = int(q["fail_after"]) if "fail_after" in q else None
        fail_times = int(q.get("fail_times", 1 << 30))
        if fail_after is not None and self.failures[name] < fail_times and len(body) > fail_after:
            self.failures[name] += 1
            await resp.write(body[:fail_after])
            await asyncio.sleep(0.01)
            request.transport.close()
            return resp

        self.active[name] += 1
        try:
            return await self._send(resp, body, q)
        finally:
            self.active[name] -= 1

    async def _send(self, resp, body, q):
        rate = int(q["rate"]) if "rate" in q else 0
        step = 16 * 1024
        try:
            for i in range(0, len(body), step):
                await resp.write(body[i : i + step])
                if rate:
                    await asyncio.sleep(step / rate)
            await resp.write_eof()
        except (ConnectionError, RuntimeError):
            pass  # client went away (pause, split, cancel)
        return resp
