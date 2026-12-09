"""The ``.tdm`` sidecar: everything needed to resume a download."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from tdm.engine.segment import Segment

PART_EXT = ".tdmpart"
STATE_EXT = ".tdm"


@dataclass
class DownloadState:
    url: str
    final_url: str
    size: int | None
    etag: str | None = None
    last_modified: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    segments: list[Segment] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "url": self.url,
            "final_url": self.final_url,
            "size": self.size,
            "etag": self.etag,
            "last_modified": self.last_modified,
            "headers": self.headers,
            "segments": [s.to_dict() for s in self.segments],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "DownloadState":
        return cls(
            url=d["url"],
            final_url=d.get("final_url") or d["url"],
            size=d.get("size"),
            etag=d.get("etag"),
            last_modified=d.get("last_modified"),
            headers=dict(d.get("headers") or {}),
            segments=[Segment.from_dict(s) for s in d.get("segments", [])],
        )


def save_state(path: Path, state: DownloadState) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state.to_dict(), f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_state(path: Path) -> DownloadState | None:
    """Load a sidecar; a missing, truncated or corrupt file returns ``None``."""
    try:
        with open(path, encoding="utf-8") as f:
            state = DownloadState.from_dict(json.load(f))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if state.size is not None:
        for s in state.segments:
            if s.start < 0 or s.end >= state.size or s.done < 0 or s.current > s.end + 1:
                return None
    return state
