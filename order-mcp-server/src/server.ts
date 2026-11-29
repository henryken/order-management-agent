// Standalone MCP server exposing the order-management operations
// (getOrderStatus / cancelOrder / approveOrder) by signaling/querying the
// order workflows in the sibling order-management-app. Agent-framework
// agnostic: the ADK and LangChain agents both consume it over MCP.
//
// Runs over Streamable HTTP (stateless, one server/transport pair per
// request — no session or SSE resumption needed for these fire-and-forget
// tool calls) rather than stdio, so it's a long-lived process other MCP
// hosts can point a URL at instead of something the Worker spawns.
import {McpServer} from '@modelcontextprotocol/sdk/server/mcp.js';
import {createMcpExpressApp} from '@modelcontextprotocol/sdk/server/express.js';
import {StreamableHTTPServerTransport} from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import {Client, Connection} from '@temporalio/client';
import {z} from 'zod';
import {createOrderOperations} from './orders.js';
import {config, temporalConnectionOptions} from './config.js';

const PORT = config.mcpServerPort;

function jsonResult(value: unknown) {
    return {content: [{type: 'text' as const, text: JSON.stringify(value)}]};
}

function log(message: string) {
    console.log(`${new Date().toISOString()} ${message}`);
}

// Wraps a tool handler to log the call, its outcome and how long it took.
function logged<A extends Record<string, unknown>>(name: string, handler: (args: A) => Promise<unknown>) {
    return async (args: A) => {
        const started = Date.now();
        log(`🔧 ${name} ${JSON.stringify(args)}`);
        try {
            const result = await handler(args);
            log(`✅ ${name} -> ${JSON.stringify(result)} (${Date.now() - started}ms)`);
            return jsonResult(result);
        } catch (err) {
            log(`❌ ${name} failed after ${Date.now() - started}ms: ${err instanceof Error ? err.message : err}`);
            throw err;
        }
    };
}

async function main() {
    const connection = await Connection.connect(temporalConnectionOptions);
    const client = new Client({connection, namespace: config.temporalNamespace});
    const orders = createOrderOperations(client);

    // Stateless mode creates a fresh McpServer/transport pair per request, so
    // build one on demand rather than sharing a single instance across calls.
    function buildServer(): McpServer {
        const server = new McpServer({name: 'order-management', version: '1.0.0'});

        server.registerTool(
            'getOrderStatus',
            {
                description:
                    'Get the current status of an order, given its order ID. ' +
                    "Returns {found: true, status: <order status>} if the order exists, or {found: false} if it doesn't.",
                inputSchema: {
                    // The operation adds the "order-" workflow-ID prefix itself, so the
                    // model should only ever pass the bare order ID here.
                    orderId: z.string().describe('The bare order ID, without any prefix.'),
                },
            },
            logged('getOrderStatus', ({orderId}: {orderId: string}) => orders.getOrderStatus({orderId}))
        );

        server.registerTool(
            'cancelOrder',
            {
                description:
                    'Cancel an order, given its order ID and a reason for the cancellation. ' +
                    "Returns {found: true} if the order exists and the cancellation was signaled, or {found: false} if it doesn't.",
                inputSchema: {
                    orderId: z.string().describe('The bare order ID, without any prefix.'),
                    reason: z.string().describe('The reason the order is being cancelled.'),
                },
            },
            logged('cancelOrder', ({orderId, reason}: {orderId: string; reason: string}) =>
                orders.cancelOrder({orderId, reason})
            )
        );

        server.registerTool(
            'approveOrder',
            {
                description:
                    'Approve an order for dispatch, given its order ID and the email address of the approver. ' +
                    "Returns {found: true} if the order exists and the approval was signaled, or {found: false} if it doesn't.",
                inputSchema: {
                    orderId: z.string().describe('The bare order ID, without any prefix.'),
                    approverEmail: z.string().describe('The email address of the person approving the order.'),
                },
            },
            logged('approveOrder', ({orderId, approverEmail}: {orderId: string; approverEmail: string}) =>
                orders.approveDispatch({orderId, approverEmail})
            )
        );

        return server;
    }

    const app = createMcpExpressApp();

    app.post('/mcp', async (req, res) => {
        // Every request is one JSON-RPC message (initialize, tools/list, tools/call, ...).
        log(`📥 POST /mcp ${req.body?.method ?? '(no method)'}`);
        try {
            const server = buildServer();
            // Omitting sessionIdGenerator (rather than passing it as `undefined`)
            // is equivalent at runtime and satisfies exactOptionalPropertyTypes.
            const transport = new StreamableHTTPServerTransport({});
            res.on('close', () => {
                transport.close();
                server.close();
            });
            // StreamableHTTPServerTransport's onclose/onerror accessors are typed
            // `T | undefined` while Transport declares them as plain optional `T`,
            // which only conflicts under this project's exactOptionalPropertyTypes.
            await server.connect(transport as unknown as Parameters<typeof server.connect>[0]);
            await transport.handleRequest(req, res, req.body);
        } catch (err) {
            log(`❌ Error handling MCP request: ${err instanceof Error ? (err.stack ?? err.message) : err}`);
            if (!res.headersSent) {
                res.status(500).json({jsonrpc: '2.0', error: {code: -32603, message: 'Internal server error'}, id: null});
            }
        }
    });

    // Stateless mode has no server-initiated stream or session to resume/close.
    const methodNotAllowed = (_req: unknown, res: import('express').Response) =>
        res.status(405).json({jsonrpc: '2.0', error: {code: -32000, message: 'Method not allowed.'}, id: null});
    app.get('/mcp', methodNotAllowed);
    app.delete('/mcp', methodNotAllowed);

    const httpServer = app.listen(PORT, () => {
        console.log(`🔌 Order-management MCP server listening on http://localhost:${PORT}/mcp`);
    });

    const shutdown = async () => {
        httpServer.close();
        await connection.close();
        process.exit(0);
    };
    process.once('SIGINT', shutdown);
    process.once('SIGTERM', shutdown);
}

main().catch((err) => {
    console.error(err);
    process.exit(1);
});
