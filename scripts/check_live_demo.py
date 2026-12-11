"""Send one real chat message to the public demo, then the same message as a stream, and fail unless both answer properly.

Uses only the public endpoints named in frontend/index.html, so it needs no secrets. The stream
check reads the events as they arrive and fails unless the run starts and finishes cleanly, the
steps pair up in the order the reply's trace lists them, every tool result belongs to a tool call,
the reply text comes after the last step and matches the final reply, and the events arrive spread
out over the run rather than all at once at the end.

    python scripts/check_live_demo.py
"""

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

QUESTION = "Do you ship to Canada, and how much does it cost?"
EXPECTED = ("19.95",)
TIMEOUT_S = 60
MIN_SPREAD_MS = 300
BROWSER_ENCODINGS = "gzip, deflate, br, zstd"
MODEL_DOWN = "the demo is up but the model API is refusing requests (billing, limits, or an outage)"

Event = tuple[float, dict[str, Any]]


def endpoint(name: str) -> str:
    match = re.search(rf'name="{name}" content="([^"]+)"', Path("frontend/index.html").read_text())
    if not match:
        raise SystemExit(f"could not find the {name} meta tag in frontend/index.html")
    return match.group(1).rstrip("/")


def question() -> bytes:
    return json.dumps({"messages": [{"role": "user", "content": QUESTION}]}).encode()


def ask(base: str) -> tuple[int, dict]:
    request = urllib.request.Request(f"{base}/chat", data=question(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, TimeoutError) as e:
        return 0, {"error": f"could not reach the demo: {getattr(e, 'reason', e)}"}


def read_events(lines: Any, started: float) -> list[Event]:
    events: list[Event] = []
    data: list[str] = []
    for raw in lines:
        line = raw.decode() if isinstance(raw, bytes) else raw
        line = line.rstrip("\r\n")
        if not line:
            if data:
                events.append(((time.monotonic() - started) * 1000, json.loads("\n".join(data))))
            data = []
        elif line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
    return events


def ask_stream(base: str) -> tuple[int, dict[str, str], list[Event] | dict]:
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream", "Accept-Encoding": BROWSER_ENCODINGS}
    request = urllib.request.Request(f"{base}/chat/stream", data=question(), headers=headers, method="POST")
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            info = {"type": response.headers.get("Content-Type", ""), "encoding": response.headers.get("Content-Encoding", "")}
            if not info["type"].startswith("text/event-stream") or info["encoding"] not in ("", "identity"):
                return response.status, info, {}
            return response.status, info, read_events(response, started)
    except urllib.error.HTTPError as e:
        try:
            return e.code, {}, json.loads(e.read())
        except ValueError:
            return e.code, {}, {}
    except (urllib.error.URLError, TimeoutError) as e:
        return 0, {}, {"error": f"could not reach the stream: {getattr(e, 'reason', e)}"}


def stream_problems(events: list[Event]) -> list[str]:
    if not events:
        return ["the stream sent no events"]
    kinds = [e["type"] for _, e in events]
    problems = []
    if kinds[0] != "RUN_STARTED":
        problems.append(f"the stream began with {kinds[0]}, not RUN_STARTED")
    if kinds[-1] != "RUN_FINISHED" or kinds.count("RUN_FINISHED") != 1:
        return [*problems, f"the stream ended with {kinds[-1]}, not one RUN_FINISHED"]
    result = events[-1][1].get("result") or {}
    steps: list[str] = []
    running = None
    for _, e in events:
        if e["type"] == "STEP_STARTED":
            if running:
                problems.append(f"{e.get('stepName')} started while {running} was still running")
            running = e.get("stepName")
            steps.append(str(running))
        elif e["type"] == "STEP_FINISHED":
            if e.get("stepName") != running:
                problems.append(f"{e.get('stepName')} finished while {running} was running")
            running = None
    if running:
        problems.append(f"{running} never finished")
    path = (result.get("trace") or {}).get("path") or []
    if steps != path:
        problems.append(f"the steps {steps} do not match the reply's path {path}")
    started = [e.get("toolCallId") for _, e in events if e["type"] == "TOOL_CALL_START"]
    ended = [e.get("toolCallId") for _, e in events if e["type"] == "TOOL_CALL_END"]
    results = [e.get("toolCallId") for _, e in events if e["type"] == "TOOL_CALL_RESULT"]
    if sorted(started) != sorted(ended):
        problems.append("a tool call started without ending, or ended without starting")
    if any(call not in started for call in results):
        problems.append("a tool result arrived for a call that never started")
    last_step = max((i for i, k in enumerate(kinds) if k == "STEP_FINISHED"), default=-1)
    first_text = next((i for i, k in enumerate(kinds) if k.startswith("TEXT_MESSAGE")), None)
    if first_text is None or first_text < last_step:
        problems.append("the reply text did not come after the last step")
    text = "".join(str(e.get("delta", "")) for _, e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    expected = result.get("lead") if result.get("pending") and result.get("lead") else result.get("response")
    if text != expected:
        problems.append("the streamed text does not match the final reply")
    if events[-1][0] - events[0][0] < MIN_SPREAD_MS:
        problems.append(f"every event arrived within {events[-1][0] - events[0][0]:.0f}ms, so the stream was held back and sent at the end")
    return problems


def check_chat(base: str) -> str:
    status, data = ask(base)
    if status == 503 and data.get("error") == "model_unavailable":
        sys.exit(MODEL_DOWN)
    answer = str(data.get("response") or "")
    if status != 200 or not answer:
        sys.exit(f"the demo did not answer: HTTP {status} {json.dumps(data)[:300]}")
    if not all(token in answer for token in EXPECTED):
        sys.exit(f"the demo answered without the expected facts {EXPECTED}: {answer[:300]}")
    return f"chat ok: HTTP {status}, release {data.get('release', 'unknown')}, {data.get('latency_s')}s"


def check_stream(base: str) -> str:
    status, info, body = ask_stream(base)
    if isinstance(body, dict):
        if status == 503 and body.get("error") == "model_unavailable":
            sys.exit(MODEL_DOWN)
        if status == 200:
            sys.exit(f"the stream came back as {info.get('type') or 'no content type'} with encoding {info.get('encoding') or 'none'}, not a plain event stream")
        sys.exit(f"the stream did not start: HTTP {status} {json.dumps(body)[:300]}")
    last = body[-1][1] if body else {}
    if last.get("type") == "RUN_ERROR":
        sys.exit(MODEL_DOWN if last.get("code") == "model_unavailable" else f"the run failed: {last.get('code')} {last.get('message')}")
    problems = stream_problems(body)
    if problems:
        sys.exit("the stream failed its checks: " + "; ".join(problems))
    result = body[-1][1]["result"]
    if not all(token in str(result.get("response") or "") for token in EXPECTED):
        sys.exit(f"the stream answered without the expected facts {EXPECTED}: {str(result.get('response'))[:300]}")
    steps = sum(1 for _, e in body if e["type"] == "STEP_STARTED")
    return f"stream ok: {len(body)} events, {steps} steps, first at {body[0][0]:.0f}ms, last at {body[-1][0]:.0f}ms, release {result.get('release', 'unknown')}"


def main() -> None:
    print(check_chat(endpoint("api-base")))
    print(check_stream(endpoint("api-stream")))


if __name__ == "__main__":
    main()
