import {createRequire} from 'node:module';
import {Client, Connection} from '@temporalio/client';
import {NativeConnection, Worker} from '@temporalio/worker';
import {GoogleAdkPlugin} from '@temporalio/google-adk-agents';
import webpack from 'webpack';
import {createActivities} from './activities.js';
import {config, temporalConnectionOptions} from './config.js';

const require = createRequire(import.meta.url);

// Must match the port order-mcp-server/src/server.ts listens on. That server is a
// separately-run long-lived process (`npm run mcp-server` in order-mcp-server), not something
// this Worker spawns — the plugin just needs its URL.
const MCP_SERVER_PORT = config.mcpServerPort;

async function runWorker() {
    const clientConnection = await Connection.connect(temporalConnectionOptions);
    const client = new Client({connection: clientConnection, namespace: config.temporalNamespace});
    const connection = await NativeConnection.connect(temporalConnectionOptions);

    const worker = await Worker.create({
        connection,
        namespace: config.temporalNamespace,
        workflowsPath: require.resolve('./workflow'),
        taskQueue: 'agent-adk-queue',
        activities: createActivities(client),
        plugins: [
            // Injects the TemporalModel activities and bundler configs, and
            // registers the orderManagement MCP toolset, consumed via
            // TemporalMCPToolset({name: 'orderManagement'}) in a Workflow.
            new GoogleAdkPlugin({
                mcpToolsets: {
                    orderManagement: () => ({
                        type: 'StreamableHTTPConnectionParams',
                        url: `http://localhost:${MCP_SERVER_PORT}/mcp`,
                    }),
                },
            }),
        ],
        bundlerOptions: {
            webpackConfigHook: (config) => {
                config.plugins ??= [];
                // @google/adk's barrel re-exports FileArtifactService (used only for
                // file:// artifact URIs, which this Workflow never touches), and it
                // needs fileURLToPath/pathToFileURL. The Workflow sandbox's `url` shim
                // only exposes URL/URLSearchParams (see @temporalio/worker's
                // module-overrides), so the real module can't bundle. Since it's an
                // eager `export ... from` re-export, IgnorePlugin isn't enough (it
                // throws "Cannot find module" as soon as the barrel loads) — redirect
                // it to an inline stub that satisfies the re-export instead.
                const stub =
                    'data:text/javascript;base64,' +
                    Buffer.from('export class FileArtifactService {}\n').toString('base64');
                config.plugins.push(
                    new webpack.NormalModuleReplacementPlugin(/(^|[/\\])file_artifact_service\.js$/, stub)
                );
                return config;
            },
        },
    });

    // Let the Worker finish in-flight Workflow/Activity tasks before exiting
    // instead of being killed mid-task.
    const shutdown = () => worker.shutdown();
    process.once('SIGINT', shutdown);
    process.once('SIGTERM', shutdown);

    console.log('👷 Starting Temporal ADK Worker...');
    await worker.run();
    await connection.close();
    await clientConnection.close();
}

runWorker().catch(console.error);
