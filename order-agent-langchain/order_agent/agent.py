"""The LangGraph agent (Functional API): an LLM call plus order tools.

getOrderStatus comes from the shared MCP server (../order-mcp-server); cancel and approve
are direct Temporal signal tasks, so both tool-wiring approaches are shown side by side.

Messages are plain dicts ({"role", "content", ...}) so they cross the Activity
boundary as ordinary JSON; LangChain message types are used only inside the tasks.
"""
from datetime import timedelta

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool, tool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.func import entrypoint as lg_entrypoint
from langgraph.func import task
from temporalio.client import Client
from temporalio.common import RetryPolicy
from temporalio.service import RPCError, RPCStatusCode

from . import config

ORDER_WORKFLOW_ID_PREFIX = "order-"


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


# Schemas for the tools that run as direct Temporal tasks.
TOOLS = [cancel_order, approve_dispatch]

# getOrderStatus is served by the shared MCP server, which also exposes cancelOrder and
# approveOrder; those stay on the direct tasks above, so only this one is loaded.
MCP_TOOL_NAMES = {"getOrderStatus"}
_mcp = MultiServerMCPClient(
    {"orderManagement": {"transport": "streamable_http", "url": config.MCP_SERVER_URL}}
)


async def _mcp_tools() -> dict[str, BaseTool]:
    return {t.name: t for t in await _mcp.get_tools() if t.name in MCP_TOOL_NAMES}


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
    ai = await model.bind_tools([*(await _mcp_tools()).values(), *TOOLS]).ainvoke([_to_lc(m) for m in messages])
    return {"role": "assistant", "content": ai.text, "tool_calls": ai.tool_calls}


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
async def get_order_status_tool(orderId: str) -> str:  # noqa: N803 (name matches the MCP tool's argument)
    """Call the MCP server's getOrderStatus tool. Runs as an Activity."""
    result = await (await _mcp_tools())["getOrderStatus"].ainvoke({"orderId": orderId})
    # MCP tool results arrive as a list of content blocks; the model only needs the text.
    if isinstance(result, str):
        return result
    return "".join(block["text"] for block in result if block.get("type") == "text")


@task
async def cancel_order_tool(order_id: str, reason: str) -> str:
    """Signal cancelOrder on the order's Workflow. Runs as an Activity."""
    return await _signal_order(order_id, "cancelOrder", reason)


@task
async def approve_dispatch_tool(order_id: str, approver_email: str) -> str:
    """Signal approveDispatch on the order's Workflow. Runs as an Activity."""
    return await _signal_order(order_id, "approveDispatch", approver_email)


# Each tool the model can call (an MCP tool or the @tool schemas above) maps to the task
# that runs it as an Activity. To add a direct tool: a @tool for the schema, a @task for
# the work, and entries here, in ALL_TASKS and in ACTIVITY_OPTIONS.
TOOL_TASKS = {
    "getOrderStatus": get_order_status_tool,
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
