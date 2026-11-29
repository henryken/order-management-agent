import asyncio

from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy

from . import config
from .workflow import OrderAssistantWorkflow


async def main() -> None:
    client = await Client.connect(config.TEMPORAL_ADDRESS, namespace=config.TEMPORAL_NAMESPACE)
    user_id = "user-123"
    workflow_id = f"agent-lc-{user_id}"

    # Start the ambient Workflow, or reuse the one already running for this user.
    handle = await client.start_workflow(
        OrderAssistantWorkflow.run,
        user_id,
        id=workflow_id,
        task_queue="agent-lc-queue",
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
    )
    print(f"🤖 Agent Workflow ready. ID: {workflow_id}")
    print("💬 Chat with the order assistant. Type 'exit' to quit.\n")

    while True:
        message = (await asyncio.to_thread(input, "you> ")).strip()
        if not message:
            continue
        if message in ("exit", "quit"):
            await handle.signal(OrderAssistantWorkflow.end_chat)
            print("👋 Ending chat session.")
            break
        reply = await handle.execute_update(OrderAssistantWorkflow.chat_message, message)
        print(f"agent> {reply}\n")


if __name__ == "__main__":
    asyncio.run(main())
