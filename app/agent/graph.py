"""Wires the nodes into the state machine. The whole control flow lives on this page."""

import asyncio
import time
from collections.abc import Callable
from typing import Any

from anthropic import AsyncAnthropic
from langgraph.graph import END, START, StateGraph

from app import live
from app.agent.nodes.context import make_context_node
from app.agent.nodes.gate import make_confirm_node, make_execute_node, make_gate_node, make_handoff_node, reconfirm_node
from app.agent.nodes.order_tools import make_order_tools_node
from app.agent.nodes.respond import make_respond_node
from app.agent.nodes.retrieve import make_retrieve_node
from app.agent.nodes.route import make_route_node
from app.agent.nodes.sanitize import sanitize_node
from app.agent.nodes.verify import verify_node
from app.agent.state import AgentState
from app.config import Settings
from app.rag.vectorstore import VectorStore


def _with_timing(state: AgentState, update: dict[str, Any] | None, node: str, started: float) -> dict[str, Any]:
    timing = {"node": node, "ms": round((time.perf_counter() - started) * 1000, 1)}
    live.step_finished(node, timing["ms"])
    return {**(update or {}), "timings": list(state.get("timings", [])) + [timing]}


def timed(node: str, fn: Callable[[AgentState], Any]) -> Callable[[AgentState], Any]:
    if asyncio.iscoroutinefunction(fn):
        async def run_async(state: AgentState) -> dict[str, Any]:
            live.step_started(node)
            started = time.perf_counter()
            return _with_timing(state, await fn(state), node, started)

        return run_async

    def run(state: AgentState) -> dict[str, Any]:
        live.step_started(node)
        started = time.perf_counter()
        return _with_timing(state, fn(state), node, started)

    return run


def _after_sanitize(state: AgentState) -> str:
    return "respond" if state.get("hard_injection") else "context"


def _after_context(state: AgentState) -> str:
    return "confirm" if state.get("pending_action") else "route"


def _after_confirm(state: AgentState) -> str:
    label = state.get("confirmation")
    if label == "confirm":
        return "execute"
    if label in ("change", "question", "addition"):
        return "route"
    return "verify"


def _after_route(state: AgentState) -> str:
    intent = state["intent"]
    if intent in ("product", "policy"):
        return "retrieve"
    if intent == "order":
        # every lookup needs the order number and the email together, so without
        # both the graph routes straight to an ask instead of trusting the model
        # to resist calling tools
        return "order_tools" if state.get("email") and state.get("order_number") else "respond"
    if intent == "handoff":
        return "handoff"
    return "respond"


def _after_order_tools(state: AgentState) -> str:
    return "gate" if state.get("candidate_action") else "verify"


def _after_gate(state: AgentState) -> str:
    return "order_tools" if state.get("gate_feedback") else "verify"


def _after_verify(state: AgentState) -> str:
    if not state.get("response"):
        return "respond"
    return "reconfirm" if state.get("confirmation") in ("question", "addition") and state.get("pending_action") else END


def build_graph(settings: Settings, store: VectorStore, tools: Any, client: Any = None):
    if tools.gated_tool_names and not hasattr(tools, "prepare"):
        raise RuntimeError("write tools need the in-process executor; the MCP client cannot run the mutation gate")
    if client is None:
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set, fill it in .env")
        client = AsyncAnthropic(api_key=settings.anthropic_api_key)

    g = StateGraph(AgentState)
    g.add_node("sanitize", timed("sanitize", sanitize_node))
    g.add_node("context", timed("context", make_context_node(settings.context_keep_messages)))
    g.add_node("confirm", timed("confirm", make_confirm_node(client, settings.router_model, settings.model_thinking)))
    g.add_node("execute", timed("execute", make_execute_node(tools)))
    g.add_node("route", timed("route", make_route_node(client, settings.router_model, bool(tools.write_tool_names), settings.model_thinking)))
    g.add_node("retrieve", timed("retrieve", make_retrieve_node(store)))
    g.add_node("order_tools", timed("order_tools", make_order_tools_node(client, settings.answer_model, tools, settings)))
    g.add_node("gate", timed("gate", make_gate_node(client, settings.router_model, tools, settings)))
    g.add_node("handoff", timed("handoff", make_handoff_node(tools)))
    g.add_node("respond", timed("respond", make_respond_node(client, settings.answer_model, settings.model_thinking)))
    g.add_node("verify", timed("verify", verify_node))
    g.add_node("reconfirm", timed("reconfirm", reconfirm_node))

    g.add_edge(START, "sanitize")
    g.add_conditional_edges("sanitize", _after_sanitize)
    g.add_conditional_edges("context", _after_context)
    g.add_conditional_edges("confirm", _after_confirm)
    g.add_edge("execute", "verify")
    g.add_conditional_edges("route", _after_route)
    g.add_edge("retrieve", "respond")
    g.add_conditional_edges("order_tools", _after_order_tools)
    g.add_conditional_edges("gate", _after_gate)
    g.add_edge("handoff", "verify")
    g.add_edge("respond", "verify")
    g.add_conditional_edges("verify", _after_verify)
    g.add_edge("reconfirm", END)

    return g.compile()
