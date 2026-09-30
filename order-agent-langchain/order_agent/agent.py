"""The LangGraph agent (Functional API): an LLM call plus a get-order-status tool.

Messages are plain dicts ({"role", "content", ...}) so they cross the Activity
boundary as ordinary JSON; LangChain message types are used only inside the tasks.
"""
from datetime import timedelta

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.func import entrypoint as lg_entrypoint
from langgraph.func import task
from temporalio.client import Client
from temporalio.common import RetryPolicy
from temporalio.service import RPCError, RPCStatusCode

from . import config

ORDER_WORKFLOW_ID_PREFIX = "order-"


@tool
def get_order_status(order_id: str) -> str:
    """Get the current status of an order, given its order ID.

    Returns {"found": true, "status": <order status>} if the order exists, or
    {"found": false} if it doesn't. Pass the bare order ID, without any prefix.
    """
    raise NotImplementedError("Executed by the get_order_status_tool task")


@tool
def cancel_order(order_id: str, reason: str) -> str:
    """Cancel an order, given its order ID and a reason for the cancellation.

    Returns {"found": true} if the order exists and the cancellation was signaled,
    or {"found": false} if it doesn't. Pass the bare order ID, without any prefix.
    """
    raise NotImplementedError("Executed by the cancel_order_tool task")


@tool
def approve_dispatch(order_id: str, approver_email: str) -> str:
    """Approve an order for dispatch, given its order ID and the email address of the approver.

    Returns {"found": true} if the order exists and the approval was signaled,
    or {"found": false} if it doesn't. Pass the bare order ID, without any prefix.
    """
    raise NotImplementedError("Executed by the approve_dispatch_tool task")


TOOLS = [get_order_status, cancel_order, approve_dispatch]

_client: Client | None = None


async def _temporal_client() -> Client:
    # Connect once and reuse the connection across tool calls.
    global _client
    if _client is None:
        _client = await Client.connect(config.TEMPORAL_ADDRESS, namespace=config.TEMPORAL_NAMESPACE)
    return _client


def _to_lc(m: dict):
    role = m["role"]
    if role == "assistant":
        return AIMessage(content=m["content"], tool_calls=m.get("tool_calls", []))
    if role == "tool":
        return ToolMessage(content=m["content"], tool_call_id=m["tool_call_id"])
    return {"system": SystemMessage, "user": HumanMessage}[role](content=m["content"])


@task
async def agent_think(messages: list[dict]) -> dict:
    """One LLM call. Runs as an Activity."""
    model = ChatOpenAI(
        model="gemini-hydrogen",
        base_url=config.GOOGLE_GEMINI_BASE_URL,
        api_key=config.GEMINI_API_KEY or "unused",
    )
    ai = await model.bind_tools(TOOLS).ainvoke([_to_lc(m) for m in messages])
    return {"role": "assistant", "content": ai.text, "tool_calls": ai.tool_calls}


@task
async def get_order_status_tool(order_id: str) -> str:
    """Query the order's Workflow (run by the separate order-management app). Runs as an Activity."""
    client = await _temporal_client()
    handle = client.get_workflow_handle(f"{ORDER_WORKFLOW_ID_PREFIX}{order_id}")
    try:
        status = await handle.query("getStatus")
    except RPCError as err:
        # No such order is a normal outcome the model can report; anything else should retry.
        if err.status == RPCStatusCode.NOT_FOUND:
            return '{"found": false}'
        raise
    return f'{{"found": true, "status": "{status}"}}'


async def _signal_order(order_id: str, signal_name: str, arg: str) -> str:
    """Signal the order's Workflow. No such order is a normal outcome the model can report."""
    client = await _temporal_client()
    handle = client.get_workflow_handle(f"{ORDER_WORKFLOW_ID_PREFIX}{order_id}")
    try:
        await handle.signal(signal_name, arg)
    except RPCError as err:
        if err.status == RPCStatusCode.NOT_FOUND:
            return '{"found": false}'
        raise
    return '{"found": true}'


@task
async def cancel_order_tool(order_id: str, reason: str) -> str:
    """Signal cancelOrder on the order's Workflow. Runs as an Activity."""
    return await _signal_order(order_id, "cancelOrder", reason)


@task
async def approve_dispatch_tool(order_id: str, approver_email: str) -> str:
    """Signal approveDispatch on the order's Workflow. Runs as an Activity."""
    return await _signal_order(order_id, "approveDispatch", approver_email)


# Each tool's schema (the @tool above) maps to the task that runs it as an Activity.
# To add a tool: a @tool for the schema, a @task for the work, and entries here,
# in ALL_TASKS and in ACTIVITY_OPTIONS.
TOOL_TASKS = {
    get_order_status.name: get_order_status_tool,
    cancel_order.name: cancel_order_tool,
    approve_dispatch.name: approve_dispatch_tool,
}


@lg_entrypoint()
async def chat_agent(messages: list[dict]) -> list[dict]:
    """Answer the latest message, calling tools as needed. Returns the full history including the reply."""
    messages = list(messages)
    while True:
        reply = await agent_think(messages)
        messages.append(reply)
        if not reply["tool_calls"]:
            return messages
        for call in reply["tool_calls"]:
            result = await TOOL_TASKS[call["name"]](**call["args"])
            messages.append({"role": "tool", "content": result, "tool_call_id": call["id"]})


ALL_TASKS = [agent_think, get_order_status_tool, cancel_order_tool, approve_dispatch_tool]

# Every task must declare where it runs. They all do I/O, so they are all Activities.
ACTIVITY_OPTIONS = {
    "agent_think": {
        "execute_in": "activity",
        "start_to_close_timeout": timedelta(seconds=60),
        "retry_policy": RetryPolicy(maximum_attempts=3),
    },
    "get_order_status_tool": {
        "execute_in": "activity",
        "start_to_close_timeout": timedelta(seconds=10),
        "retry_policy": RetryPolicy(maximum_attempts=2),
    },
    "cancel_order_tool": {
        "execute_in": "activity",
        "start_to_close_timeout": timedelta(seconds=10),
        "retry_policy": RetryPolicy(maximum_attempts=2),
    },
    "approve_dispatch_tool": {
        "execute_in": "activity",
        "start_to_close_timeout": timedelta(seconds=10),
        "retry_policy": RetryPolicy(maximum_attempts=2),
    },
}
