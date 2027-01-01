import asyncio
import logging
from datetime import datetime
from typing import Any

from .db import Store
from .models import LOCAL_TIME
from .ws import DeviceHub

logger = logging.getLogger(__name__)


async def run_due_jobs_once(
    store: Store, hub: DeviceHub | None = None, now: datetime | None = None
) -> list[dict[str, Any]]:
    current = now or datetime.now(LOCAL_TIME)
    pending = store.list_scheduled_jobs(status="pending")
    fired_actions: list[dict[str, Any]] = []

    for job in pending:
        run_at = datetime.fromisoformat(job["run_at"])
        if run_at.tzinfo is None:
            run_at = run_at.replace(tzinfo=LOCAL_TIME)
        if run_at > current:
            continue

        store.mark_job_fired(job["id"])
        payload = {"task_id": job["task_id"], **job["payload"]}
        action = store.create_device_action(job["task_id"], "SHOW_REMINDER", payload)
        fired_actions.append(action)
        if hub is not None:
            await hub.broadcast_action(action)

        remaining = store.list_scheduled_jobs(task_id=job["task_id"], status="pending")
        if not remaining:
            task = store.get_task(job["task_id"])
            if task and task["status"] == "scheduled":
                store.update_task_status(job["task_id"], "completed")

    return fired_actions


class SchedulerService:
    def __init__(self, store: Store, hub: DeviceHub, poll_seconds: float = 5.0) -> None:
        self.store = store
        self.hub = hub
        self.poll_seconds = poll_seconds
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is None:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop(), name="jarvis-scheduler")

    async def stop(self) -> None:
        if self._task is not None:
            self._stop_event.set()
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await run_due_jobs_once(self.store, self.hub)
            except Exception as exc:
                logger.exception("Scheduler loop error: %s", exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.poll_seconds)
            except asyncio.TimeoutError:
                continue
