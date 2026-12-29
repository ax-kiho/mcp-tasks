import json
from xml.etree import ElementTree as ET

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


def task_outcome(task: dict) -> tuple[str, str]:
    status = task["status"]
    if "result" in task:
        result = task["result"]
        return ("failed" if result.get("isError") else status), result_text(result)
    return status, task.get("error", {}).get(
        "message", f"현재 작업 상태는 {status}입니다."
    )


def task_notification(job: Job) -> HumanMessage:
    task_id = job["task"]["taskId"]
    status, body = task_outcome(job["task"])
    root = ET.Element("task-notification")
    ET.SubElement(root, "task-id").text = task_id
    ET.SubElement(root, "tool-name").text = job["tool"]
    ET.SubElement(root, "status").text = status
    ET.SubElement(root, "result" if status == "completed" else "error").text = body
    ET.indent(root)
    return add_notification_metadata(
        HumanMessage(content=ET.tostring(root, encoding="unicode")),
        source="mcp_task",
        data={"task_id": task_id, "tool": job["tool"], "status": status},
    )


async def on_completed(thread_id: str, job: Job) -> None:
    task_id = job["task"]["taskId"]
    await get_client().runs.create(
        thread_id,
        "agent",
        input={"messages": [task_notification(job)], "jobs": {task_id: job}},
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


def lookup_job(task_id: str, runtime: ToolRuntime[None, State]) -> Job | ToolMessage:
    job = runtime.state.get("jobs", {}).get(task_id)
    if job is None:
        return ToolMessage(
            content="현재 대화에서 해당 작업 ID를 찾을 수 없습니다.",
            tool_call_id=runtime.tool_call_id,
            status="error",
        )
    return job


@tool
async def get_task_status(
    task_id: str, runtime: ToolRuntime[None, State]
) -> dict | ToolMessage:
    """사용자가 진행 상황을 물을 때만 현재 대화의 작업 ID로 상태를 한 번 조회합니다."""
    job = lookup_job(task_id, runtime)
    if isinstance(job, ToolMessage):
        return job
    task = (await client.refresh(job))["task"]
    return {
        key: task[key] for key in ("taskId", "status", "statusMessage") if key in task
    }


@tool
def get_task_result(
    task_id: str, runtime: ToolRuntime[None, State]
) -> str | ToolMessage:
    """현재 대화에서 완료된 작업의 결과 원문을 작업 ID로 다시 조회합니다."""
    job = lookup_job(task_id, runtime)
    if isinstance(job, ToolMessage):
        return job
    status, body = task_outcome(job["task"])
    if status == "completed":
        return body
    return ToolMessage(content=body, tool_call_id=runtime.tool_call_id, status="error")
