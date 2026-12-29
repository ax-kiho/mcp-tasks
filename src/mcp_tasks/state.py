import operator
from typing import Annotated, NotRequired

from langchain.agents import AgentState

from mcp_tasks.client import Job


class State(AgentState):
    jobs: NotRequired[Annotated[dict[str, Job], operator.or_]]
