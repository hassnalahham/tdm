"""Starts and stops queues at their scheduled times, and the on-complete power actions."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from datetime import datetime, time, timedelta

from tdm.manager.queue import DAY_NAMES

log = logging.getLogger(__name__)


def parse_hhmm(value: str | None) -> time | None:
    if not value:
        return None
    try:
        h, m = value.strip().split(":")[:2]
        return time(int(h), int(m))
    except ValueError:
        return None


def crossed(at: time, prev: datetime, now: datetime) -> datetime | None:
    """The moment ``at`` that falls in (prev, now], if any (handles midnight)."""
    day = prev.date()
    while day <= now.date():
        moment = datetime.combine(day, at)
        if prev < moment <= now:
            return moment
        day += timedelta(days=1)
    return None


def day_allowed(queue: dict, moment: datetime) -> bool:
    if (queue.get("mode") or "daily") == "once":
        return True
    days = [d.strip() for d in (queue.get("days") or "").split(",") if d.strip()]
    return DAY_NAMES[moment.weekday()] in days


class Scheduler:
    def __init__(self, manager, interval: float = 15.0) -> None:
        self.manager = manager
        self.interval = interval
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        prev = datetime.now()
        while True:
            await asyncio.sleep(self.interval)
            now = datetime.now()
            try:
                self.tick(prev, now)
            except Exception:
                log.exception("scheduler tick failed")
            prev = now

    def tick(self, prev: datetime, now: datetime) -> None:
        for q in self.manager.queues.all():
            if q.get("start_enabled"):
                at = parse_hhmm(q.get("start_time"))
                moment = crossed(at, prev, now) if at else None
                if moment and day_allowed(q, moment):
                    log.info("scheduler: starting %s", q["name"])
                    self.manager.start_queue(q["id"])
                    if (q.get("mode") or "daily") == "once":
                        self.manager.update_queue(q["id"], start_enabled=0)
            if q.get("stop_enabled"):
                at = parse_hhmm(q.get("stop_time"))
                moment = crossed(at, prev, now) if at else None
                if moment and day_allowed(q, moment):
                    log.info("scheduler: stopping %s", q["name"])
                    self.manager.stop_queue(q["id"])
                    if (q.get("mode") or "daily") == "once":
                        self.manager.update_queue(q["id"], stop_enabled=0)


def power_action(action: str, force: bool = False) -> None:
    """Shut down, sleep or hibernate the computer. ``exit``/``none`` are handled by the app."""
    if action not in ("shutdown", "sleep", "hibernate"):
        return
    log.info("power action: %s", action)
    if sys.platform == "win32":
        if action == "shutdown":
            cmd = ["shutdown", "/s", "/t", "0"] + (["/f"] if force else [])
        elif action == "hibernate":
            cmd = ["shutdown", "/h"]
        else:
            cmd = ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]
    elif sys.platform == "darwin":
        cmd = {"shutdown": ["osascript", "-e", 'tell app "System Events" to shut down'],
               "sleep": ["pmset", "sleepnow"], "hibernate": ["pmset", "sleepnow"]}[action]
    else:
        cmd = ["systemctl", {"shutdown": "poweroff", "sleep": "suspend", "hibernate": "hibernate"}[action]]
    subprocess.Popen(cmd)
