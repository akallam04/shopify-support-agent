"""Turns the graph's live events and the finished turn into AG-UI protocol events."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from ag_ui.core import (
    BaseEvent,
    CustomEvent,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
    StepFinishedEvent,
    StepStartedEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    TextMessageStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from ag_ui.encoder import EventEncoder

ENCODER = EventEncoder()
CONTENT_TYPE = ENCODER.get_content_type()
KEEP_ALIVE = ": keep-alive\n\n"


def encode(event: BaseEvent) -> str:
    return ENCODER.encode(event)


async def with_keep_alive(chunks: AsyncIterator[str], every: float) -> AsyncIterator[str]:
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def pump() -> None:
        try:
            async for chunk in chunks:
                queue.put_nowait(chunk)
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(pump())
    try:
        while True:
            try:
                async with asyncio.timeout(every):
                    chunk = await queue.get()
            except TimeoutError:
                yield KEEP_ALIVE
                continue
            if chunk is None:
                break
            yield chunk
        await task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def run_started(thread_id: str, run_id: str) -> BaseEvent:
    return RunStartedEvent(thread_id=thread_id, run_id=run_id)


def from_live(chunk: dict[str, Any]) -> list[BaseEvent]:
    event = chunk.get("event")
    if event == "step_started":
        return [StepStartedEvent(step_name=chunk["node"])]
    if event == "step_finished":
        return [StepFinishedEvent(step_name=chunk["node"], metadata={"ms": chunk["ms"]})]
    if event == "tool_started":
        call_id = chunk["id"]
        return [
            ToolCallStartEvent(tool_call_id=call_id, tool_call_name=chunk["name"], metadata={"kind": chunk["tool_kind"]}),
            ToolCallArgsEvent(tool_call_id=call_id, delta=json.dumps(chunk["args"])),
            ToolCallEndEvent(tool_call_id=call_id),
        ]
    if event == "tool_finished":
        result = chunk["result"]
        content = result if isinstance(result, str) else json.dumps(result)
        return [ToolCallResultEvent(message_id=f"result_{chunk['id']}", tool_call_id=chunk["id"], content=content, role="tool")]
    if event == "gate":
        value = {k: chunk[k] for k in ("action", "waiting", "allowed", "checks", "steps")}
        return [CustomEvent(name="gate", value=value)]
    if event == "source_check":
        return [CustomEvent(name="source_check", value={"outcome": chunk["outcome"], "failed": chunk["failed"]})]
    return []


def finished(thread_id: str, run_id: str, body: dict[str, Any]) -> list[BaseEvent]:
    text = body.get("lead") if body.get("pending") and body.get("lead") else body["response"]
    message_id = f"msg_{run_id}"
    return [
        TextMessageStartEvent(message_id=message_id, role="assistant"),
        TextMessageContentEvent(message_id=message_id, delta=text),
        TextMessageEndEvent(message_id=message_id),
        RunFinishedEvent(thread_id=thread_id, run_id=run_id, result=body),
    ]


def run_error(code: str, message: str) -> BaseEvent:
    return RunErrorEvent(message=message, code=code)
