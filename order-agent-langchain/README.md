# Order management agent: LangGraph on Temporal (Python)

A chat agent for order management, built with LangGraph and the Temporal LangGraph plugin
(Public Preview). Each user gets one ambient Temporal Workflow, and chat happens through a
Workflow Update. Deliberately bare for now (no tools).

- `order_agent/agent.py`: `@entrypoint` with one `agent_think` task (the LLM call), run as an Activity
- `order_agent/workflow.py`: `OrderAssistantWorkflow` (`chat_message` Update, `end_chat` Signal)

```
uv sync
temporal server start-dev            # if not already running
uv run python -m order_agent.worker
uv run python -m order_agent.client  # in another terminal
```

Requires the LiteLLM proxy (see `../litellm`) and `GOOGLE_GEMINI_BASE_URL` and `GEMINI_API_KEY` in `../.env`.
Keep `workflow.py` free of imports that do I/O (e.g. langchain), or the Workflow sandbox rejects it.
