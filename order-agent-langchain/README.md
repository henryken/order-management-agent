# Order management agent: LangGraph on Temporal (Python)

A chat agent for order management, built with LangGraph and the Temporal LangGraph plugin
(Public Preview). Each user gets one ambient Temporal Workflow, and chat happens through a
Workflow Update. Tools: get order status (via the shared [`order-mcp-server`](../order-mcp-server)),
cancel order and approve dispatch (direct Temporal signal tasks).

- `order_agent/agent.py`: `@entrypoint` with `agent_think` task (the LLM call) and `get_order_status_tool` task (calls the MCP server's `getOrderStatus`), each run as an Activity
- `order_agent/workflow.py`: `OrderAssistantWorkflow` (`chat_message` Update, `end_chat` Signal)

```
uv sync
temporal server start-dev            # if not already running
npm run mcp-server                    # in ../order-mcp-server, the shared MCP server
uv run python -m order_agent.worker
uv run python -m order_agent.client  # in another terminal
```

Requires the LiteLLM proxy (see `../litellm`) and `GOOGLE_GEMINI_BASE_URL` and `GEMINI_API_KEY` in `../.env`.
Keep `workflow.py` free of imports that do I/O (e.g. langchain), or the Workflow sandbox rejects it.
