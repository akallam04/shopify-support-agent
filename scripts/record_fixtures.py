"""Record the replies the browser tests and the UI audit replay, from the deployed API.

    python -m scripts.record_fixtures                   # every conversation
    python -m scripts.record_fixtures --only product    # only the named ones, keeping the rest as saved

Writes tests/e2e/fixtures.json: short conversations (a cancel then no, a return then yes, a cancel then
a question, two order lookups, and a product question). The session token is dropped from each reply.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any

import httpx

OUT = Path("tests/e2e/fixtures.json")
API_RE = re.compile(r'name="api-base" content="([^"]+)"')
CANCEL = "Please cancel order #1023. My email is maya.thompson@example.com. I ordered it by mistake."
FLOWS = {
    "cancel-decline": [CANCEL, "No"],
    "return-confirm": ["I want to return the rain jacket from order #1022. It is too big. My email is jordan.lee@example.com.", "Yes"],
    "cancel-question": [CANCEL, "Before I decide, what is your return policy?"],
    "track": ["Where is my order #1001? My email is maya.thompson@example.com"],
    "lookup-open": ["Where is my order #1023? My email is maya.thompson@example.com"],
    "product": ["I need a tent and a sleeping bag for a cold weekend trip. What do you have?"],
}


def record_flow(client: httpx.Client, api: str, flow: str, says: list[str]) -> list[dict[str, Any]]:
    history: list[dict[str, str]] = []
    token = None
    out = []
    for turn, say in enumerate(says, start=1):
        history.append({"role": "user", "content": say})
        data = client.post(f"{api}/chat", json={"messages": history, "session_state": token}).json()
        token = data.get("session_state")
        history.append({"role": "assistant", "content": data["response"]})
        out.append({"flow": flow, "user_turn": turn, "last": say, "response": {**data, "session_state": None}})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="*", choices=sorted(FLOWS), default=None)
    args = parser.parse_args()
    api = API_RE.search(Path("frontend/index.html").read_text()).group(1).rstrip("/")
    wanted = args.only or list(FLOWS)
    with httpx.Client(timeout=90) as client:
        fresh = {flow: record_flow(client, api, flow, FLOWS[flow]) for flow in wanted}
    saved = json.loads(OUT.read_text()) if OUT.exists() and args.only else []
    kept = {f["flow"]: [] for f in saved}
    for f in saved:
        kept[f["flow"]].append(f)
    fixtures = [f for flow in FLOWS for f in fresh.get(flow, kept.get(flow, []))]
    OUT.write_text(json.dumps(fixtures, indent=1) + "\n")
    print(f"wrote {len(fixtures)} replies to {OUT}")


if __name__ == "__main__":
    main()
