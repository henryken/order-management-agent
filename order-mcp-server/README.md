# Order MCP server

Streamable HTTP MCP server exposing `getOrderStatus`, `cancelOrder` and `approveOrder`
(backed by Temporal queries/signals on the `order-<id>` workflows). Shared by
[`order-agent-adk`](../order-agent-adk) and [`order-agent-langchain`](../order-agent-langchain).

```
npm install
npm run mcp-server         # http://localhost:${MCP_SERVER_PORT:-3100}/mcp
npm run mcp-list-tools    # in another terminal
```
