import asyncio
from collections.abc import Awaitable, Callable
from contextvars import Context

from mcp_tasks.client import Job, refresh


class TaskManager:
    def __init__(self, on_completed: Callable[[str, Job], Awaitable[None]]):
        self._on_completed = on_completed
        self._tasks: dict[tuple[str, str], asyncio.Task[None]] = {}

    def register(self, job: Job, thread_id: str) -> None:
        key = (thread_id, job["task"]["taskId"])
        if key in self._tasks:
            return

        task = asyncio.create_task(self._monitor(job, thread_id), context=Context())
        self._tasks[key] = task
        task.add_done_callback(lambda _: self._tasks.pop(key))

    async def _monitor(self, job: Job, thread_id: str) -> None:
        finished = await refresh(job, wait=True)
        await self._on_completed(thread_id, finished)
