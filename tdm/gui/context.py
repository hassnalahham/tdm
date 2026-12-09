"""Everything the windows need, passed around as one object."""

from __future__ import annotations

from dataclasses import dataclass

from tdm.gui.bridge import Bridge, EngineThread
from tdm.manager.manager import DownloadManager
from tdm.storage.settings import Settings


@dataclass
class Context:
    engine: EngineThread
    bridge: Bridge
    manager: DownloadManager
    settings: Settings

    def call(self, fn, *args, on_done=None, on_error=None) -> None:
        """Run ``fn(*args)`` in the engine loop; callbacks run on the GUI thread."""
        self.bridge.run(fn, on_done, on_error, *args)

    def run(self, coro, on_done=None, on_error=None) -> None:
        self.bridge.run(coro, on_done, on_error)
