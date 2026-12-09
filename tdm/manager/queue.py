"""Named download queues (Main, Synchronization, user queues) and their ordering."""

from __future__ import annotations

from tdm.storage.db import MAIN_QUEUE, SYNC_QUEUE, Database

BUILTIN_QUEUES = (MAIN_QUEUE, SYNC_QUEUE)
ON_COMPLETE_ACTIONS = ("none", "exit", "sleep", "hibernate", "shutdown")
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Queues:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.items: dict[int, dict] = {q["id"]: q for q in db.list_queues()}

    def all(self) -> list[dict]:
        return sorted(self.items.values(), key=lambda q: q["id"])

    def get(self, queue_id: int) -> dict | None:
        return self.items.get(queue_id)

    def create(self, name: str, **fields) -> int:
        fields.setdefault("days", ",".join(DAY_NAMES))
        qid = self.db.add_queue(name, **fields)
        self.items[qid] = next(q for q in self.db.list_queues() if q["id"] == qid)
        return qid

    def update(self, queue_id: int, **fields) -> None:
        if fields.get("on_complete", "none") not in ON_COMPLETE_ACTIONS:
            raise ValueError(f"unknown on_complete action {fields['on_complete']!r}")
        self.db.update_queue(queue_id, **fields)
        self.items[queue_id].update(fields)

    def delete(self, queue_id: int) -> None:
        if queue_id in BUILTIN_QUEUES:
            raise ValueError("Built-in queues cannot be deleted")
        self.db.delete_queue(queue_id)
        self.items.pop(queue_id, None)


def ordered_members(downloads: dict[int, dict], queue_id: int) -> list[int]:
    members = [d for d in downloads.values() if d.get("queue_id") == queue_id]
    members.sort(key=lambda d: (d.get("queue_pos") if d.get("queue_pos") is not None else 1 << 30, d["id"]))
    return [d["id"] for d in members]
