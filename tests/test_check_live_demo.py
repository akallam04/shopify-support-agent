import copy
import json
from pathlib import Path

import pytest

from scripts.check_live_demo import read_events, stream_problems

STREAMS = json.loads(Path("tests/e2e/streams.json").read_text())["streams"]


def recorded(name: str) -> list[tuple[float, dict]]:
    return [(float(item["at_ms"]), copy.deepcopy(item["event"])) for item in STREAMS[name]["events"]]


@pytest.mark.parametrize("name", sorted(STREAMS))
def test_the_recorded_streams_pass_every_check(name: str) -> None:
    assert stream_problems(recorded(name)) == []


def test_a_stream_without_its_finish_fails() -> None:
    events = recorded("track")[:-1]
    assert stream_problems(events) == [f"the stream ended with {events[-1][1]['type']}, not one RUN_FINISHED"]


def test_steps_out_of_order_fail() -> None:
    events = recorded("track")
    starts = [i for i, (_, e) in enumerate(events) if e["type"] == "STEP_STARTED"]
    events[starts[2]][1]["stepName"], events[starts[3]][1]["stepName"] = events[starts[3]][1]["stepName"], events[starts[2]][1]["stepName"]
    assert any("do not match the reply's path" in p for p in stream_problems(events))


def test_a_tool_result_without_its_call_fails() -> None:
    events = [(at, e) for at, e in recorded("cancel") if not (e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "cancel_order")]
    assert "a tool result arrived for a call that never started" in stream_problems(events)


def test_text_that_differs_from_the_final_reply_fails() -> None:
    events = recorded("track")
    for _, e in events:
        if e["type"] == "TEXT_MESSAGE_CONTENT":
            e["delta"] = "Something else."
    assert "the streamed text does not match the final reply" in stream_problems(events)


def test_events_that_all_arrive_at_the_end_fail() -> None:
    events = [(3000.0, e) for _, e in recorded("track")]
    assert any("held back and sent at the end" in p for p in stream_problems(events))


def test_the_reader_handles_crlf_comments_and_other_fields() -> None:
    lines = [b": keep-alive\r\n", b"event: message\r\n", b'data: {"type": "RUN_STARTED"}\r\n', b"\r\n", b'data: {"type":\n', b'data: "RUN_FINISHED"}\n', b"\n"]
    assert [e["type"] for _, e in read_events(lines, 0.0)] == ["RUN_STARTED", "RUN_FINISHED"]
