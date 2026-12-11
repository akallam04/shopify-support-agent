import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import asdict
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import agui, live
from app.main import RESTING_MESSAGE
from app.session import Session, issue, verify
from tests.test_sandbox_api import CANCEL, KEY, MAYA, ROUTE, Down, Scripted, client_for, post

ASK = [{"role": "user", "content": f"Cancel #1023, {MAYA}, ordered by mistake."}]
STATUS = [{"role": "user", "content": f"What is happening with #1023? {MAYA}"}]
WRONG_TOTAL = "Your order #1023 came to $999.00 in total."
FIXED = "Your order #1023 is with us and I can help with it."
FLOW_EVENTS = {"STEP_STARTED", "STEP_FINISHED", "TOOL_CALL_START", "TOOL_CALL_ARGS", "TOOL_CALL_END", "TOOL_CALL_RESULT", "CUSTOM"}


def cancel_script() -> Scripted:
    return Scripted({"route": [ROUTE], "order_tools": [("cancel_order", CANCEL)]})


def rewrite_script() -> Scripted:
    return Scripted({"route": [ROUTE], "order_tools": [WRONG_TOTAL, FIXED]})


def stream(client: TestClient, messages: list[dict[str, str]], token: str | None = None) -> httpx.Response:
    body = {"messages": messages, "session_state": token, "thread_id": "chat_1"}
    return client.post("/chat/stream", json=body, headers={"Origin": "https://demo.test"})


def events(resp: httpx.Response) -> list[dict[str, Any]]:
    return [json.loads(block.removeprefix("data: ")) for block in resp.text.split("\n\n") if block.startswith("data: ")]


def kinds(evs: list[dict[str, Any]]) -> list[str]:
    return [e["type"] for e in evs]


def custom(evs: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [e["value"] for e in evs if e["type"] == "CUSTOM" and e["name"] == name]


def streamed(script: Scripted, messages: list[dict[str, str]]) -> tuple[httpx.Response, list[dict[str, Any]]]:
    client, _ = client_for(script)
    with client:
        resp = stream(client, messages)
    return resp, events(resp)


def test_the_stream_starts_the_run_then_sends_steps_and_tools_then_the_text_then_the_result() -> None:
    resp, evs = streamed(cancel_script(), ASK)
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers.get("access-control-allow-origin")
    first, last = evs[0], evs[-1]
    assert first["type"] == "RUN_STARTED" and first["threadId"] == "chat_1" and first["runId"]
    assert last["type"] == "RUN_FINISHED" and (last["threadId"], last["runId"]) == (first["threadId"], first["runId"])
    assert kinds(evs)[-4:-1] == ["TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END"]
    assert set(kinds(evs)[1:-4]) <= FLOW_EVENTS
    result = last["result"]
    assert result["pending"]["action"] == "cancel_order" and result["lead"] is None
    assert evs[-3]["delta"] == result["response"]
    assert [e["toolCallName"] for e in evs if e["type"] == "TOOL_CALL_START"] == ["get_order_status", "cancel_order"]
    assert [e["metadata"]["kind"] for e in evs if e["type"] == "TOOL_CALL_START"] == ["tool", "policy_check"]


@pytest.mark.parametrize("script, messages", [(cancel_script, ASK), (rewrite_script, STATUS)])
def test_every_step_finishes_in_order_with_the_times_the_trace_reports(script: Any, messages: list[dict[str, str]]) -> None:
    _, evs = streamed(script(), messages)
    steps = [e for e in evs if e["type"] in ("STEP_STARTED", "STEP_FINISHED")]
    assert [e["type"] for e in steps] == ["STEP_STARTED", "STEP_FINISHED"] * (len(steps) // 2)
    assert all(a["stepName"] == b["stepName"] for a, b in zip(steps[::2], steps[1::2]))
    trace = evs[-1]["result"]["trace"]
    assert [e["stepName"] for e in steps[::2]] == trace["path"]
    assert [{"node": e["stepName"], "ms": e["metadata"]["ms"]} for e in steps[1::2]] == trace["nodes"]


def test_tool_results_arrive_inside_their_step_before_it_finishes() -> None:
    _, evs = streamed(cancel_script(), ASK)
    at = {(e["type"], e.get("stepName")): i for i, e in enumerate(evs)}
    lookup = next(i for i, e in enumerate(evs) if e["type"] == "TOOL_CALL_RESULT")
    assert at[("STEP_STARTED", "order_tools")] < lookup < at[("STEP_FINISHED", "order_tools")]
    result = json.loads(evs[lookup]["content"])
    assert result["order_number"] == "#1023"


def normalized(body: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(body))
    out.pop("latency_s")
    out["trace"]["nodes"] = [{**n, "ms": 0} for n in out["trace"]["nodes"]]
    session = asdict(verify(out.pop("session_state"), KEY.encode(), datetime.now(timezone.utc)))
    session.pop("sid")
    return {**out, "session": session}


@pytest.mark.parametrize("script, messages", [(cancel_script, ASK), (rewrite_script, STATUS)])
def test_the_result_is_the_chat_body_apart_from_latency(script: Any, messages: list[dict[str, str]]) -> None:
    _, evs = streamed(script(), messages)
    client, _ = client_for(script())
    with client:
        chat = post(client, messages)
    assert chat.headers["content-type"] == "application/json"
    assert normalized(evs[-1]["result"]) == normalized(chat.json())


def test_the_reply_text_waits_for_the_last_source_check_and_comes_in_one_piece() -> None:
    _, evs = streamed(rewrite_script(), STATUS)
    last_verify = max(i for i, e in enumerate(evs) if e["type"] == "STEP_FINISHED" and e["stepName"] == "verify")
    first_text = kinds(evs).index("TEXT_MESSAGE_START")
    assert last_verify < first_text
    pieces = [e["delta"] for e in evs if e["type"] == "TEXT_MESSAGE_CONTENT"]
    assert pieces == [FIXED] == [evs[-1]["result"]["response"]]
    assert WRONG_TOTAL not in json.dumps(evs)


def test_a_rewrite_shows_two_source_checks() -> None:
    _, evs = streamed(rewrite_script(), STATUS)
    assert custom(evs, "source_check") == [{"outcome": "rewrite", "failed": ["numbers"]}, {"outcome": "passed", "failed": []}]
    trace = evs[-1]["result"]["trace"]
    assert trace["path"][-3:] == ["verify", "respond", "verify"] and trace["rewrites"] == 1


def test_a_cancel_waits_at_the_gate_and_the_yes_runs_the_write_once() -> None:
    client, _ = client_for(cancel_script())
    with client:
        first = events(stream(client, ASK))
        held = first[-1]["result"]
        yes = ASK + [{"role": "assistant", "content": held["response"]}, {"role": "user", "content": "yes"}]
        second = events(stream(client, yes, held["session_state"]))
    gate = custom(first, "gate")
    assert gate == [{**gate[0], "action": "cancel_order", "waiting": True, "allowed": True, "checks": held["pending"]["checks"]}]
    assert [s["step"] for s in gate[0]["steps"]] == ["reason_check", "policy", "confirmation_requested"]
    assert not any(e.get("stepName") == "execute" for e in first)
    assert [e["stepName"] for e in second if e["type"] == "STEP_STARTED"].count("execute") == 1
    writes = [e for e in second if e["type"] == "TOOL_CALL_START" and e["metadata"]["kind"] == "tool" and e["toolCallName"] == "cancel_order"]
    assert len(writes) == 1
    done = second[-1]["result"]
    assert "is cancelled" in done["response"] and done["pending"] is None
    assert verify(done["session_state"], KEY.encode(), datetime.now(timezone.utc)).mutations == [{"action": "cancel_order", "args": CANCEL}]


def test_a_question_while_a_change_waits_sends_only_the_answer_as_text() -> None:
    answer = "Any refund goes back to the original payment method."
    client, _ = client_for(Scripted({"route": [ROUTE, ROUTE], "confirm": ["question"], "order_tools": [("cancel_order", CANCEL), answer]}))
    with client:
        held = events(stream(client, ASK))[-1]["result"]
        asked = ASK + [{"role": "assistant", "content": held["response"]}, {"role": "user", "content": "Will the refund go back to my card?"}]
        evs = events(stream(client, asked, held["session_state"]))
    result = evs[-1]["result"]
    assert result["pending"] and result["lead"] == answer and result["response"].startswith(answer)
    assert [e["delta"] for e in evs if e["type"] == "TEXT_MESSAGE_CONTENT"] == [answer]
    assert evs[-1]["result"]["trace"]["path"][-2:] == ["verify", "reconfirm"]


def test_a_model_outage_ends_the_stream_with_run_error_and_no_result() -> None:
    resp, evs = streamed(Down(), [{"role": "user", "content": "Where is my order?"}])
    assert resp.status_code == 200 and evs[0]["type"] == "RUN_STARTED"
    assert evs[-1] == {"type": "RUN_ERROR", "message": RESTING_MESSAGE, "code": "model_unavailable"}
    assert "RUN_FINISHED" not in kinds(evs) and "TEXT_MESSAGE_START" not in kinds(evs)
    client, _ = client_for(Down())
    with client:
        chat = post(client, [{"role": "user", "content": "Where is my order?"}]).json()
    assert (chat["error"], chat["message"]) == (evs[-1]["code"], evs[-1]["message"])


def test_errors_found_before_the_run_return_the_chat_json_not_a_stream() -> None:
    client, _ = client_for(Scripted({}))
    spent = issue(Session(tokens_used=60000), KEY.encode(), datetime.now(timezone.utc))
    long = [{"role": "user", "content": "x" * 4000}, {"role": "assistant", "content": "y" * 4000}] * 2 + [{"role": "user", "content": "z" * 4000}]
    with client:
        capped = stream(client, [{"role": "user", "content": "hi"}], spent)
        too_long = stream(client, long)
        wrong_turn = stream(client, [{"role": "assistant", "content": "hi"}])
        chat_capped = post(client, [{"role": "user", "content": "hi"}], spent)
    for resp, status, code in ((capped, 429, "session_limit"), (too_long, 413, "conversation_too_long"), (wrong_turn, 422, "bad_request")):
        assert resp.status_code == status and resp.headers["content-type"] == "application/json"
        assert resp.json()["error"] == code
    assert capped.json() == chat_capped.json()


def test_a_thread_id_must_be_short_and_plain() -> None:
    client, _ = client_for(Scripted({}))
    with client:
        resp = client.post("/chat/stream", json={"messages": STATUS, "thread_id": "x" * 65})
    assert resp.status_code == 422 and resp.headers["content-type"] == "application/json"


def test_the_stream_never_carries_an_unmasked_email() -> None:
    client, _ = client_for(cancel_script())
    with client:
        first = stream(client, ASK)
        held = events(first)[-1]["result"]
        yes = ASK + [{"role": "assistant", "content": held["response"]}, {"role": "user", "content": "yes"}]
        second = stream(client, yes, held["session_state"])
    for resp in (first, second):
        assert MAYA not in resp.text
    args = [json.loads(e["delta"]) for e in events(first) if e["type"] == "TOOL_CALL_ARGS"]
    assert args[0]["email"] != MAYA and args[0]["email"].endswith("@example.com")


def test_each_stream_logs_one_line_without_the_message(capsys: pytest.CaptureFixture[str]) -> None:
    client, _ = client_for(cancel_script())
    with client:
        stream(client, ASK)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    chats = [line for line in lines if line.get("event") == "chat"]
    assert len(chats) == 1 and chats[0]["status"] == 200 and chats[0]["stream"] is True
    assert "ordered by mistake" not in json.dumps(chats[0]) and MAYA not in json.dumps(chats[0])


def test_the_live_helper_does_nothing_outside_a_streamed_run() -> None:
    live.emit("step_started", node="route")
    live.gate_ran({}, {}, "cancel_order")
    live.source_checked("passed", [])
    assert live.tool_started("get_order_status", {"email": MAYA}).startswith("call_")


async def chunks(*items: Any) -> AsyncIterator[str]:
    for item in items:
        if isinstance(item, float):
            await asyncio.sleep(item)
        elif isinstance(item, Exception):
            raise item
        else:
            yield item


def collect(source: AsyncIterator[str], every: float) -> list[str]:
    async def run() -> list[str]:
        return [chunk async for chunk in agui.with_keep_alive(source, every)]

    return asyncio.run(run())


def test_a_quiet_stream_gets_keep_alive_lines_and_keeps_its_events_in_order() -> None:
    out = collect(chunks("a", 0.2, "b", 0.2, "c"), 0.01)
    assert [chunk for chunk in out if chunk != agui.KEEP_ALIVE] == ["a", "b", "c"]
    assert out[-1] == "c"
    assert out.index("b") - out.index("a") > 1 and out.index("c") - out.index("b") > 1


def test_a_stream_without_pauses_gets_no_keep_alive() -> None:
    assert collect(chunks("a", "b", "c"), 1.0) == ["a", "b", "c"]


def test_an_error_in_the_stream_comes_through_after_the_earlier_chunks() -> None:
    got: list[str] = []

    async def run() -> None:
        async for chunk in agui.with_keep_alive(chunks("a", ValueError("boom")), 1.0):
            got.append(chunk)

    with pytest.raises(ValueError, match="boom"):
        asyncio.run(run())
    assert got == ["a"]


def slow_run(cleaned: list[str]) -> AsyncIterator[str]:
    async def run() -> AsyncIterator[str]:
        try:
            yield "a"
            await asyncio.sleep(10)
            yield "b"
        finally:
            cleaned.append("cleaned")

    return run()


def test_closing_the_stream_early_stops_the_run_and_lets_it_clean_up() -> None:
    cleaned: list[str] = []

    async def run() -> str:
        stream = agui.with_keep_alive(slow_run(cleaned), 1.0)
        first = await anext(stream)
        await stream.aclose()
        return first

    assert asyncio.run(run()) == "a" and cleaned == ["cleaned"]


def test_a_dropped_client_cancels_the_run_and_lets_it_clean_up() -> None:
    cleaned: list[str] = []
    got: list[str] = []

    async def run() -> None:
        async def consume() -> None:
            async for chunk in agui.with_keep_alive(slow_run(cleaned), 1.0):
                got.append(chunk)

        task = asyncio.create_task(consume())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert got == ["a"] and cleaned == ["cleaned"]


class Slow(Scripted):
    async def create(self, **kwargs: Any) -> SimpleNamespace:
        await asyncio.sleep(0.2)
        return await super().create(**kwargs)


def test_a_slow_step_sends_keep_alive_comments_and_the_same_events(monkeypatch: pytest.MonkeyPatch) -> None:
    _, quick = streamed(cancel_script(), ASK)
    monkeypatch.setattr("app.main.KEEP_ALIVE_SECONDS", 0.01)
    resp, slow = streamed(Slow(cancel_script().script), ASK)
    blocks = resp.text.split("\n\n")[:-1]
    assert agui.KEEP_ALIVE.strip() in blocks
    assert all(block == agui.KEEP_ALIVE.strip() or block.startswith("data: ") for block in blocks)
    assert kinds(slow) == kinds(quick)
