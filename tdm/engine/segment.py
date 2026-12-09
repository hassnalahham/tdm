"""Segments of a file and dynamic splitting."""

from __future__ import annotations

from dataclasses import dataclass

MIN_SPLIT = 1024 * 1024  # 1 MB


@dataclass
class Segment:
    start: int
    end: int  # inclusive; -1 = unknown (stream until EOF)
    done: int = 0

    @property
    def current(self) -> int:
        return self.start + self.done

    @property
    def length(self) -> int:
        return self.end - self.start + 1 if self.end >= 0 else -1

    @property
    def remaining(self) -> int:
        if self.end < 0:
            return 0
        return max(0, self.end - self.current + 1)

    @property
    def finished(self) -> bool:
        return self.end >= 0 and self.current > self.end

    def to_dict(self) -> dict:
        return {"start": self.start, "end": self.end, "done": self.done}

    @classmethod
    def from_dict(cls, d: dict) -> "Segment":
        return cls(int(d["start"]), int(d["end"]), int(d.get("done", 0)))


def make_segments(size: int, count: int, min_size: int = MIN_SPLIT) -> list[Segment]:
    """Split ``size`` bytes into up to ``count`` equal segments of at least ``min_size``."""
    if size <= 0:
        return []
    count = max(1, min(count, size // max(1, min_size) or 1))
    base = size // count
    segments = []
    start = 0
    for i in range(count):
        end = size - 1 if i == count - 1 else start + base - 1
        segments.append(Segment(start, end))
        start = end + 1
    return segments


def split_segment(seg: Segment) -> Segment:
    """Give the second half of what ``seg`` still has to download to a new segment."""
    mid = seg.current + seg.remaining // 2
    new = Segment(mid, seg.end)
    seg.end = mid - 1
    return new


def pick_split(segments: list[Segment], busy: set[int], min_split: int) -> Segment | None:
    """The busy segment with the most bytes left, if it is worth splitting."""
    best = None
    for s in segments:
        if id(s) in busy and not s.finished and (best is None or s.remaining > best.remaining):
            best = s
    if best is not None and best.remaining > max(min_split, 1):
        return best
    return None
