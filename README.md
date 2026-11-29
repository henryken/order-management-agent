# Order management agent

A chat agent that manages orders in the sibling `order-management-app`, both running on Temporal:

- [`order-agent-adk`](order-agent-adk): TypeScript, Google ADK
- [`order-agent-langchain`](order-agent-langchain): Python, LangChain/LangGraph
- [`order-mcp-server`](order-mcp-server): shared MCP server exposing the order operations as tools

Both use the LiteLLM proxy in [`litellm`](litellm) and the shared `.env` at the repo root
(see `.env.example`). Each has its own task queue and workflow IDs, so they can run side by side.
