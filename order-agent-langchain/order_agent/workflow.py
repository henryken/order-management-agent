"""Ambient per-user chat Workflow."""
import asyncio

from temporalio import workflow
from temporalio.langgraph import entrypoint

AGENT_NAME = "order-agent"


@workflow.defn
class OrderAssistantWorkflow:
    def __init__(self) -> None:
        self._history: list[dict] = [{"role": "system", "content": "You are an intelligent order management agent."}]
        self._chat_ended = False
        self._lock = asyncio.Lock()  # one chat turn at a time

    @workflow.run
    async def run(self, user_id: str) -> None:
        # Stay alive handling chat Updates until the user ends the chat.
        await workflow.wait_condition(lambda: self._chat_ended)
        await workflow.wait_condition(workflow.all_handlers_finished)

    @workflow.update
    async def chat_message(self, message: str) -> str:
        async with self._lock:
            messages = [*self._history, {"role": "user", "content": message}]
            self._history = await entrypoint(AGENT_NAME).ainvoke(messages)
            reply = self._history[-1]["content"]
        workflow.logger.info("Agent response: %s", reply)
        return reply

    @workflow.signal
    def end_chat(self) -> None:
        self._chat_ended = True
