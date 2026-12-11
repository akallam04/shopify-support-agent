import json
import threading
import time
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

FRONTEND = Path("frontend")
STREAMS = json.loads(Path("tests/e2e/streams.json").read_text())["streams"]
HOLDS: dict[str, threading.Event] = {}
KEEP_ALIVE = b": keep-alive\n\n"
KEEP_ALIVE_SECONDS = 0.5


def event_key(event: dict[str, Any]) -> str:
    return f"{event['type']}:{event.get('stepName') or event.get('toolCallName') or event.get('name') or ''}"


def release(key: str) -> None:
    HOLDS.setdefault(key, threading.Event()).set()


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass

    def do_POST(self) -> None:
        plan = {k: v[0] for k, v in parse_qs(self.cookie("stream")).items()}
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        said = [m["content"] for m in body.get("messages", []) if m.get("role") == "user"]
        stream = next((s for s in STREAMS.values() if said == [s["ask"]]), None)
        if self.path != "/chat/stream" or not plan or stream is None:
            self.send_error(501)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            for item in stream["events"]:
                key = event_key(item["event"])
                if plan.get("cut") == key:
                    return
                if plan.get("hold") == key:
                    hold = HOLDS.setdefault(plan["key"], threading.Event())
                    for _ in range(int(20 / KEEP_ALIVE_SECONDS)):
                        if hold.wait(KEEP_ALIVE_SECONDS):
                            break
                        self.wfile.write(KEEP_ALIVE)
                        self.wfile.flush()
                time.sleep(float(plan.get("gap", "0.03")))
                self.wfile.write(f"data: {json.dumps(item['event'])}\n\n".encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def cookie(self, name: str) -> str:
        for part in (self.headers.get("Cookie") or "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == name:
                return value
        return ""
