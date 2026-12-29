from langchain.agents import create_agent
from langchain.mcp import MCPAdapter

from mcp_tasks.client import MCP_URL
from mcp_tasks.model import model
from mcp_tasks.state import State
from mcp_tasks.tools import call_mcp_tool, get_task_result, get_task_status


async def graph():
    async with MCPAdapter(MCP_URL) as adapter:
        tools = await adapter.list_tools()
        return create_agent(
            model=model,
            tools=[*tools, get_task_status, get_task_result],
            middleware=[call_mcp_tool],
            state_schema=State,
            system_prompt=(
                "백그라운드 작업이 접수되면 결과를 기다리지 않고 다른 요청을 처리하세요. "
                "작업 결과는 완료 시 자동으로 전달됩니다."
            ),
        )
