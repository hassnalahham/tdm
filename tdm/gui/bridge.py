"""Run the asyncio engine in a background thread and talk to it from Qt safely."""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading
from typing import Any, Callable, Coroutine

from PySide6.QtCore import QObject, Signal


class EngineThread:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="tdm-engine", daemon=True)

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(10)

    def _run(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.call_soon(self._ready.set)
        self.loop.run_forever()

    def submit(self, coro: Coroutine) -> concurrent.futures.Future:
        return asyncio.run_coroutine_threadsafe(coro, self.loop)

    def call(self, fn: Callable, *args, **kwargs) -> concurrent.futures.Future:
        """Run a plain function inside the loop; returns a future with its result."""

        async def _wrap():
            return fn(*args, **kwargs)

        return self.submit(_wrap())

    def stop(self, timeout: float = 10) -> None:
        if not self._thread.is_alive():
            return
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout)


class Bridge(QObject):
    """Moves engine events and callbacks onto the GUI thread."""

    event = Signal(str, dict)
    _invoke = Signal(object)

    def __init__(self, engine: EngineThread) -> None:
        super().__init__()
        self.engine = engine
        self._invoke.connect(lambda fn: fn())

    def listener(self, event: str, data: dict) -> None:  # called in the engine thread
        self.event.emit(event, dict(data))

    def later(self, fn: Callable[[], Any]) -> None:
        """Run ``fn`` on the GUI thread (safe to call from any thread)."""
        self._invoke.emit(fn)

    def run(
        self,
        work: Coroutine | Callable,
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[BaseException], None] | None = None,
        *args,
    ) -> None:
        fut = self.engine.submit(work) if asyncio.iscoroutine(work) else self.engine.call(work, *args)

        def done(f: concurrent.futures.Future) -> None:
            exc = f.exception()
            if exc is not None:
                if on_error:
                    self.later(lambda: on_error(exc))
            elif on_done:
                result = f.result()
                self.later(lambda: on_done(result))

        fut.add_done_callback(done)
