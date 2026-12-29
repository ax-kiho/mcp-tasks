import math
import os
from typing import TypedDict

from fastmcp import Client
from fastmcp_tasks import ToolTask
from fastmcp_tasks.client_models import ClientCreateTaskResult
from mcp.types import Result

MCP_URL = os.getenv("MCP_URL") or "http://127.0.0.1:8000/mcp"


class Job(TypedDict):
    tool: str
    arguments: dict
    task: dict


def snapshot(result: Result) -> dict:
    return result.model_dump(
        mode="json", by_alias=True, exclude_none=True, exclude={"meta"}
    )


async def refresh(job: Job, *, wait: bool = False) -> Job:
    if not wait and job["task"]["status"] != "working":
        return job

    async with Client(MCP_URL, mode="auto") as client:
        created = ClientCreateTaskResult.model_validate(job["task"])
        task = ToolTask(client, job["tool"], created)
        status = await task.wait(timeout=math.inf) if wait else await task.status()
        return {**job, "task": snapshot(status)}
