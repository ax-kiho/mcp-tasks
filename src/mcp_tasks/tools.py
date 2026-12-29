import json

from fastmcp_tasks.client_models import ClientCreateTaskResult
from langchain.agents.middleware import ToolCallRequest, wrap_tool_call
from langchain.messages import HumanMessage, ToolMessage
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import add_notification_metadata
from langgraph.types import Command
from langgraph_sdk import get_client
from mcp.client import UnexpectedClaimedResult

from mcp_tasks import client
from mcp_tasks.client import Job
from mcp_tasks.state import State
from mcp_tasks.task_manager import TaskManager


def result_text(result: dict) -> str:
    content = result.get("content", [])
    if len(content) == 1 and content[0]["type"] == "text":
        return content[0]["text"]
    return json.dumps(result.get("structuredContent", content), ensure_ascii=False)


async def on_completed(thread_id: str, job: Job) -> None:
    task = job["task"]
    task_id = task["taskId"]
    result = task.get("result", {})
    status = "failed" if result.get("isError") else task["status"]
    body = (
        result_text(result) if result else task.get("error", {}).get("message", status)
    )
    message = add_notification_metadata(
        HumanMessage(
            content=f"{job['tool']} 작업 결과 ({task_id}, {status})\n\n{body}"
        ),
        source="mcp_task",
        data={"task_id": task_id, "status": status},
    )
    await get_client().runs.create(
        thread_id,
        "agent",
        input={"messages": [message], "jobs": {task_id: job}},
        multitask_strategy="enqueue",
    )


task_manager = TaskManager(on_completed=on_completed)


@wrap_tool_call
async def call_mcp_tool(request: ToolCallRequest, handler):
    try:
        return await handler(request)
    except UnexpectedClaimedResult as exc:
        if not isinstance(exc.result, ClientCreateTaskResult):
            raise
        result = client.snapshot(exc.result)

    call = request.tool_call
    task_id = result["taskId"]
    job = Job(tool=call["name"], arguments=call["args"], task=result)
    task_manager.register(job, request.runtime.execution_info.thread_id)
    message = ToolMessage(
        content=json.dumps(result, ensure_ascii=False),
        name=call["name"],
        tool_call_id=call["id"],
    )
    return Command(update={"messages": [message], "jobs": {task_id: job}})


@tool
async def get_task_status(
    task_id: str, runtime: ToolRuntime[None, State]
) -> dict | ToolMessage:
    """사용자가 진행 상황을 물을 때만 현재 대화의 작업 ID로 상태를 한 번 조회합니다."""
    job = runtime.state.get("jobs", {}).get(task_id)
    if job is None:
        return ToolMessage(
            content="현재 대화에서 해당 작업 ID를 찾을 수 없습니다.",
            tool_call_id=runtime.tool_call_id,
            status="error",
        )
    task = (await client.refresh(job))["task"]
    return {
        key: task[key] for key in ("taskId", "status", "statusMessage") if key in task
    }
