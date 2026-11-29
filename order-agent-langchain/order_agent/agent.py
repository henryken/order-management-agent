"""The LangGraph agent (Functional API): a single LLM call per chat message, no tools yet.

Messages are plain dicts ({"role", "content"}) so they cross the Activity
boundary as ordinary JSON; LangChain message types are used only inside the task.
"""
from datetime import timedelta

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.func import entrypoint as lg_entrypoint
from langgraph.func import task
from temporalio.common import RetryPolicy

from . import config


def _to_lc(m: dict):
    return {"system": SystemMessage, "user": HumanMessage, "assistant": AIMessage}[m["role"]](content=m["content"])


@task
async def agent_think(messages: list[dict]) -> dict:
    """One LLM call. Runs as an Activity."""
    model = ChatOpenAI(
        model="gemini-hydrogen",
        base_url=config.GOOGLE_GEMINI_BASE_URL,
        api_key=config.GEMINI_API_KEY or "unused",
    )
    ai = await model.ainvoke([_to_lc(m) for m in messages])
    return {"role": "assistant", "content": ai.text}


@lg_entrypoint()
async def chat_agent(messages: list[dict]) -> list[dict]:
    """Answer the latest message. Returns the full history including the reply."""
    return [*messages, await agent_think(messages)]


ALL_TASKS = [agent_think]

# Every task must declare where it runs. The LLM call does I/O, so it is an Activity.
ACTIVITY_OPTIONS = {
    "agent_think": {
        "execute_in": "activity",
        "start_to_close_timeout": timedelta(seconds=60),
        "retry_policy": RetryPolicy(maximum_attempts=3),
    },
}
