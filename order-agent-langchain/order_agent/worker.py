import asyncio
import logging

from temporalio.client import Client
from temporalio.langgraph import LangGraphPlugin
from temporalio.worker import Worker

from . import config
from .agent import ACTIVITY_OPTIONS, ALL_TASKS, chat_agent
from .workflow import AGENT_NAME, OrderAssistantWorkflow


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    client = await Client.connect(config.TEMPORAL_ADDRESS, namespace=config.TEMPORAL_NAMESPACE)
    plugin = LangGraphPlugin(
        entrypoints={AGENT_NAME: chat_agent},
        tasks=ALL_TASKS,
        activity_options=ACTIVITY_OPTIONS,
    )
    worker = Worker(
        client,
        task_queue="agent-lc-queue",
        workflows=[OrderAssistantWorkflow],
        plugins=[plugin],
    )
    print("👷 Starting Temporal LangGraph Worker...")
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
