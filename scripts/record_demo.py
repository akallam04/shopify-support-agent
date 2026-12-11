"""Record the tour conversation and the README GIF together, so they always show the same release.

    python -m scripts.record_demo              # one return and a yes on the deployed API, then the GIF
    python -m scripts.record_demo --gif-only   # rebuild the GIF from the saved conversation, no API call

Writes frontend/data/tour.json (the conversation the 60-second tour replays), docs/demo.gif (that
same conversation played on the local site at 1440 by 900 and saved at 1080 by 675: the request typed
into the Ask box on the home page, the assistant console opening from it, and each reply arriving as
a live event stream, so the agent panel beside the chat lights each step as it runs, the order card
shows before the reply, and the gate holds the change), and docs/demo.json (which release and date
the GIF shows). The local site builds each reply's events with the page's own live.js and sends them
at the step times recorded in the reply. The session token is dropped, since neither the tour nor the
GIF sends it.
"""

import argparse
import functools
import io
import json
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any

import httpx
from PIL import Image
from playwright.sync_api import Page, sync_playwright

from scripts.local_server import LocalServer

FRONTEND = Path("frontend")
TOUR = FRONTEND / "data" / "tour.json"
GIF = Path("docs/demo.gif")
GIF_INFO = Path("docs/demo.json")
API_RE = re.compile(r'name="api-base" content="([^"]+)"')
SAYS = (
    "I want to return the rain jacket from order #1022. It is too big. My email is jordan.lee@example.com.",
    "Yes",
)
VIEW = {"width": 1440, "height": 900}
SAVED = (1080, 675)
RUN_STEP_MS = 60
ACCENTS = ("#2fd0a8", "#14a37f", "#8ee6cd", "#f2c46d", "#3b8fe0")
SWATCH_H = 40
SETTLE_MS = 1300
CURSOR_CSS = """
#demo-cursor { position: fixed; z-index: 9999; width: 26px; height: 26px; margin: -13px 0 0 -13px; border: 2px solid #fff;
  border-radius: 50%; background: rgba(19, 32, 42, 0.35); box-shadow: 0 4px 14px rgba(19, 32, 42, 0.35); pointer-events: none;
  transition: left 0.7s cubic-bezier(0.16, 1, 0.3, 1), top 0.7s cubic-bezier(0.16, 1, 0.3, 1), transform 0.15s ease; }
#demo-cursor.is-down { transform: scale(0.75); }
"""


def record(api: str) -> dict[str, Any]:
    history: list[dict[str, str]] = []
    token = None
    turns = []
    with httpx.Client(timeout=90) as client:
        for say in SAYS:
            history.append({"role": "user", "content": say})
            data = client.post(f"{api}/chat", json={"messages": history, "session_state": token}).json()
            token = data.get("session_state")
            history.append({"role": "assistant", "content": data["response"]})
            turns.append({"user": say, "response": {**data, "session_state": None}})
    if not turns[0]["response"].get("pending") or not any(g.get("step") == "executed" for g in turns[1]["response"]["trace"]["gate"]):
        raise SystemExit("the recorded conversation did not go through the card and the yes")
    now = datetime.now()
    return {"recorded_on": f"{now:%B} {now.day}, {now.year}", "release": turns[0]["response"]["release"], "turns": turns}


STREAM: dict[str, list[dict[str, Any]]] = {"events": []}


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        events, STREAM["events"] = STREAM["events"], []
        if self.path != "/chat/stream" or not events:
            self.send_error(501)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        last = 0.0
        for item in events:
            time.sleep(max(0.0, item["at"] - last) / 1000)
            last = item["at"]
            self.wfile.write(f"data: {json.dumps(item['event'])}\n\n".encode())
            self.wfile.flush()


@contextmanager
def serve() -> Iterator[str]:
    server = LocalServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(FRONTEND)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()


class Frames:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.images: list[Image.Image] = []
        self.durations: list[int] = []

    def grab(self, hold_ms: int) -> None:
        shot = Image.open(io.BytesIO(self.page.screenshot())).convert("RGB").resize(SAVED, Image.Resampling.LANCZOS)
        self.images.append(shot)
        self.durations.append(hold_ms)

    def run(self, total_ms: int, step_ms: int = 120) -> None:
        for _ in range(max(1, total_ms // step_ms)):
            self.page.wait_for_timeout(step_ms)
            self.grab(step_ms)

    def film(self, selector: str, step_ms: int = 120, limit_ms: int = 20000) -> None:
        started = last = time.monotonic()
        self.grab(step_ms)
        while not self.page.locator(selector).count() and time.monotonic() - started < limit_ms / 1000:
            self.page.wait_for_timeout(step_ms)
            now = time.monotonic()
            self.durations[-1] = round((now - last) * 1000)
            last = now
            self.grab(step_ms)

    def save(self, path: Path) -> None:
        keys = self.images[:: max(1, len(self.images) // 8)]
        band = SAVED[1] * len(keys)
        strip = Image.new("RGB", (SAVED[0], band + SWATCH_H * len(ACCENTS)))
        for i, img in enumerate(keys):
            strip.paste(img, (0, i * SAVED[1]))
        for i, color in enumerate(ACCENTS):
            strip.paste(color, (0, band + i * SWATCH_H, SAVED[0], band + (i + 1) * SWATCH_H))
        palette = strip.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        frames = [img.quantize(palette=palette, dither=Image.Dither.NONE) for img in self.images]
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=self.durations, loop=0, optimize=False, disposal=1)


TYPE_CHUNK = 12
STILL_HERO = ".hero__sky::after, .ask::after { animation-play-state: paused !important; }"
SHOW_STEPS = "(n) => { const steps = document.querySelector('#agentSteps').closest('section'); n.scrollTo({ top: n.scrollTop + steps.getBoundingClientRect().top - n.getBoundingClientRect().top - 24, behavior: 'smooth' }); }"
CURSOR_HOST = "(() => { const c = document.querySelector('#demo-cursor'); const host = document.querySelector('#chat[open]') || document.body; if (c.parentElement !== host) host.append(c); })()"


def move_cursor(page: Page, frames: Frames, selector: str) -> None:
    page.evaluate(CURSOR_HOST)
    box = page.locator(selector).first.bounding_box()
    page.evaluate("([x, y]) => { const c = document.querySelector('#demo-cursor'); c.style.left = x + 'px'; c.style.top = y + 'px'; }", [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2])
    frames.run(720)


def tap(page: Page, frames: Frames, selector: str) -> None:
    move_cursor(page, frames, selector)
    page.evaluate("document.querySelector('#demo-cursor').classList.add('is-down')")
    frames.grab(160)
    page.evaluate("document.querySelector('#demo-cursor').classList.remove('is-down')")
    page.locator(selector).first.click()


def queue_reply(page: Page, response: dict[str, Any]) -> None:
    STREAM["events"] = page.evaluate("(data) => Live.eventsFromReply(data)", response)


def record_gif(conversation: dict[str, Any]) -> int:
    turns = conversation["turns"]
    with serve() as site, sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_context(viewport=VIEW, device_scale_factor=2, reduced_motion="no-preference").new_page()
        page.route("**/health", lambda route: route.fulfill(json={"status": "ok", "release": conversation["release"]}))
        page.route("**/chat", lambda route: route.abort())
        page.goto(site)
        page.evaluate("document.fonts.ready.then(() => true)")
        page.wait_for_timeout(2400)
        page.add_style_tag(content=CURSOR_CSS + STILL_HERO)
        page.evaluate("const c = document.createElement('div'); c.id = 'demo-cursor'; c.style.left = '1080px'; c.style.top = '760px'; document.body.append(c);")
        frames = Frames(page)
        frames.grab(1600)
        tap(page, frames, "#askInput")
        said = turns[0]["user"]
        for start in range(0, len(said), TYPE_CHUNK):
            page.locator("#askInput").press_sequentially(said[start : start + TYPE_CHUNK])
            frames.grab(90)
        frames.grab(600)
        queue_reply(page, turns[0]["response"])
        page.locator("#askInput").press("Enter")
        frames.film(".confirm", RUN_STEP_MS)
        frames.run(SETTLE_MS, 260)
        frames.grab(2200)
        queue_reply(page, turns[1]["response"])
        tap(page, frames, ".confirm__actions .btn--primary")
        frames.film(".outcome--done", RUN_STEP_MS)
        frames.run(SETTLE_MS, 260)
        frames.grab(2200)
        page.locator("#agentBody").evaluate(SHOW_STEPS)
        frames.run(840)
        frames.grab(3400)
        browser.close()
    frames.save(GIF)
    return len(frames.images)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gif-only", action="store_true")
    args = parser.parse_args()
    if args.gif_only:
        conversation = json.loads(TOUR.read_text())
    else:
        api = API_RE.search((FRONTEND / "index.html").read_text()).group(1).rstrip("/")
        conversation = record(api)
        TOUR.write_text(json.dumps(conversation, indent=1) + "\n")
        print(f"wrote {TOUR}")
    count = record_gif(conversation)
    info = {"release": conversation["release"], "recorded_on": conversation["recorded_on"], "conversation": str(TOUR), "frames": count}
    GIF_INFO.write_text(json.dumps(info, indent=1) + "\n")
    print(f"wrote {GIF} ({count} frames, {GIF.stat().st_size // 1024} KB) and {GIF_INFO}")


if __name__ == "__main__":
    main()
