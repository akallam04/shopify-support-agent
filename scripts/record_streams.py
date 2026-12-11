"""Record real AG-UI event streams from the deployed POST /chat/stream for the browser tests.

    python -m scripts.record_streams                  # base URL from the api-stream meta tag
    python -m scripts.record_streams --base <url>     # before the meta tag exists

Sends two messages, an order lookup and a cancel that waits at the gate, keeps the time each
event arrived, and writes tests/e2e/streams.json. The session token is dropped from each result.
"""

import argparse
import json
import re
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx

OUT = Path("tests/e2e/streams.json")
STREAM_RE = re.compile(r'name="api-stream" content="([^"]+)"')
ORIGIN = "https://shopify-support-agent.vercel.app"
ASKS = {
    "track": "Where is my order #1001? My email is maya.thompson@example.com",
    "cancel": "Please cancel order #1023. My email is maya.thompson@example.com. I ordered it by mistake.",
}


def stream_base() -> str:
    match = STREAM_RE.search(Path("frontend/index.html").read_text())
    if not match:
        raise SystemExit("no api-stream meta tag in frontend/index.html, pass --base")
    return match.group(1)


def record(client: httpx.Client, base: str, name: str, ask: str) -> list[dict[str, Any]]:
    body = {"messages": [{"role": "user", "content": ask}], "thread_id": f"record_{name}"}
    events = []
    started = time.perf_counter()
    with client.stream("POST", f"{base}/chat/stream", json=body, headers={"Origin": ORIGIN}) as resp:
        allowed = resp.headers.get("access-control-allow-origin")
        if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("text/event-stream"):
            raise SystemExit(f"{name}: HTTP {resp.status_code} {resp.headers.get('content-type')}")
        for line in resp.iter_lines():
            if line.startswith("data: "):
                events.append({"at_ms": round((time.perf_counter() - started) * 1000), "event": json.loads(line[6:])})
    last = events[-1]["event"] if events else {}
    if last.get("type") != "RUN_FINISHED":
        raise SystemExit(f"{name}: the stream ended with {last.get('type')}")
    last["result"]["session_state"] = None
    print(f"{name}: {len(events)} events, first at {events[0]['at_ms']}ms, result at {events[-1]['at_ms']}ms, CORS {allowed}")
    return events


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base")
    parser.add_argument("--only", nargs="*", choices=sorted(ASKS))
    args = parser.parse_args()
    base = (args.base or stream_base()).rstrip("/")
    saved = json.loads(OUT.read_text()) if OUT.exists() else {"streams": {}}
    with httpx.Client(timeout=60) as client:
        for name, ask in ASKS.items():
            if args.only and name not in args.only:
                continue
            saved["streams"][name] = {"ask": ask, "events": record(client, base, name, ask)}
    saved["recorded_on"] = date.today().strftime("%B %-d, %Y")
    OUT.write_text(json.dumps(saved, indent=1) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
