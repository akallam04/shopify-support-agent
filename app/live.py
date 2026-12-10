"""Step, tool, gate and source check events sent while the graph runs, for POST /chat/stream."""

import json
import uuid
from typing import Any

from langgraph.config import get_stream_writer

from app.privacy import masked


def emit(event: str, **data: Any) -> None:
    try:
        writer = get_stream_writer()
    except RuntimeError:
        return
    writer({"event": event, **data})


def step_started(node: str) -> None:
    emit("step_started", node=node)


def step_finished(node: str, ms: float) -> None:
    emit("step_finished", node=node, ms=ms)


def tool_started(name: str, args: dict[str, Any]) -> str:
    from app.trace import tool_view

    call_id = f"call_{uuid.uuid4().hex[:12]}"
    view = tool_view({"name": name, "args": args, "result": ""})
    emit("tool_started", id=call_id, name=view["name"], tool_kind=view["kind"], args=view["args"])
    return call_id


def tool_finished(call_id: str, name: str, args: dict[str, Any], result: str) -> None:
    from app.trace import tool_view

    view = tool_view({"name": name, "args": args, "result": result})
    emit("tool_finished", id=call_id, name=view["name"], tool_kind=view["kind"], result=view["result"])


def gate_ran(state: dict[str, Any], update: dict[str, Any], action: str) -> None:
    steps = masked(list(update.get("gate_trace") or [])[len(state.get("gate_trace") or []) :])
    pending = update.get("pending_action")
    policy = next((s for s in reversed(steps) if s.get("step") == "policy"), None)
    emit(
        "gate",
        action=action,
        waiting=bool(pending),
        allowed=None if policy is None else bool(policy.get("allowed")),
        checks=list(pending.get("checks") or []) if pending else [],
        steps=steps,
    )


def source_checked(outcome: str, checks: list[dict[str, Any]]) -> None:
    emit("source_check", outcome=outcome, failed=[c["check"] for c in checks if not c.get("ok")])


def result_text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value)
