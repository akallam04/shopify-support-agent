"""Make the link preview images from the real site.

    python -m scripts.make_og [--out frontend]

Serves frontend/ on a local port and drives it in Chromium, with chat replies taken from the
recorded fixtures, so nothing reaches the API. For og.png it starts the recorded cancel request
from tests/e2e/streams.json and pauses the stream while the gate holds the change. At that point
the chat shows the order card and the agent panel shows the lit map with the gate waiting. It
captures those parts at twice the size and lays them out beside the headline and the measured
result from frontend/data/results.json. For og-42.png it opens the page of the 42 on the pair
where the prompt-only run changed the order on the same turn the gated run held it, picking the
shortest such turn, and captures that turn from both sides. Both images are 1200 by 630. The
headline and figures are set at 22 pixels or more so they stay readable when a preview is shown
small.
"""

import argparse
import base64
import json
import threading
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.sync_api import Browser, Page, sync_playwright

from scripts.ui_audit import HOLDS, recorded, serve

HEADLINE = json.loads(Path("frontend/data/results.json").read_text())["headline"]
THE_42 = json.loads(Path("frontend/data/the-42.json").read_text())
HOLD = "TEXT_MESSAGE_START:"
WIDTH, HEIGHT = 1200, 630
SMALLEST_TEXT = 22
SPAN = """(selectors) => {
  const boxes = selectors.map((s) => document.querySelector(s).getBoundingClientRect());
  const [pad, below] = selectors.length > 2 ? [14, 30] : [6, 6];
  const left = Math.max(0, Math.min(...boxes.map((b) => b.left)) - pad);
  const top = Math.min(...boxes.map((b) => b.top)) - pad;
  const right = Math.min(innerWidth, Math.max(...boxes.map((b) => b.right)) + pad);
  return { x: left, y: top, width: right - left, height: Math.max(...boxes.map((b) => b.bottom)) + below - top };
}"""
CHAT = ["#log .msg--user", "#log .msg--live", "#log .msg--card .order-card"]
CAPTION = ["#agentTrail [data-trail-tag]", "#agentTrail [data-trail-line]"]
TURN = """(n) => ['prompt', 'code'].map((side) => {
  const turn = document.querySelector(`.side--${side} .turn[data-turn="${n}"]`).getBoundingClientRect();
  const slip = document.querySelector(`.side--${side} .turn[data-turn="${n}"] .slip`);
  const next = slip.nextElementSibling;
  const end = Math.min(slip.getBoundingClientRect().bottom + 12, next ? next.getBoundingClientRect().top - 1 : Infinity);
  return { x: turn.left + scrollX, y: turn.top + scrollY, width: turn.width, height: end - turn.top };
})"""
FITS = """[...document.body.children].every((part) => {
  const box = part.getBoundingClientRect();
  return box.bottom <= innerHeight - 20 && box.right <= innerWidth - 20 && part.scrollHeight <= part.clientHeight + 1 && part.scrollWidth <= part.clientWidth + 1;
})"""

STYLE = """
html, body { margin: 0; width: 1200px; height: 630px; overflow: hidden; background: var(--snow); }
body { display: grid; grid-template-columns: 452px minmax(0, 1fr); gap: 40px; box-sizing: border-box; padding: 50px 50px 50px 60px; color: var(--ink); font-family: var(--font); }
img { display: block; }
.og-words { display: flex; flex-direction: column; min-width: 0; }
.og-brand { width: auto; height: 40px; align-self: flex-start; }
.og-words h1 { margin: 34px 0 0; font-family: var(--display); font-size: 54px; font-weight: 800; line-height: 1.03; letter-spacing: -0.035em; }
.og-result { margin-top: auto; }
.og-result p { margin: 0 0 12px; color: var(--granite); font-size: 22px; line-height: 1.3; }
.og-figures { padding: 4px 20px; border: 1px solid var(--line); border-radius: 18px; background: var(--paper); }
.og-figures > div { display: grid; grid-template-columns: 68px auto minmax(0, 1fr); align-items: baseline; padding: 10px 0 12px; }
.og-figures > div + div { border-top: 1px solid var(--line-soft); }
.og-figures strong { text-align: right; font-family: var(--display); font-size: 56px; font-weight: 800; line-height: 1; letter-spacing: -0.03em; }
.og-figures small { padding-left: 8px; color: var(--granite); font-size: 24px; font-weight: 700; white-space: nowrap; }
.og-figures span { padding-left: 16px; font-size: 23px; font-weight: 650; white-space: nowrap; }
.og-off strong { color: var(--rose); }
.og-on strong { color: var(--pine); }
.og-console { display: grid; grid-template-columns: 52% 48%; min-width: 0; overflow: hidden; border: 1px solid var(--line); border-radius: 20px; background: var(--paper); box-shadow: 0 24px 60px rgba(19, 32, 42, 0.16); }
.og-chat { display: flex; flex-direction: column; min-width: 0; }
.og-chat img { width: 100%; height: auto; }
.og-chat .og-reply { width: calc(100% - 20px); margin: auto 10px; }
.og-panel { display: flex; flex-direction: column; align-items: center; gap: 14px; min-width: 0; padding: 22px 18px; background: var(--night-deep); }
.og-panel .og-caption { align-self: flex-start; width: auto; max-width: 100%; height: 44px; }
.og-panel .og-map { width: 100%; height: auto; margin-top: auto; margin-bottom: auto; }
.og-pair { display: grid; grid-template-columns: 1fr 1fr; align-content: start; gap: 12px 14px; min-width: 0; padding: 20px; border: 1px solid var(--line); border-radius: 20px; background: var(--frost); box-shadow: 0 24px 60px rgba(19, 32, 42, 0.12); }
.og-pair img { width: 100%; height: auto; }
.og-side { display: grid; align-content: start; gap: 12px; min-width: 0; padding: 14px; border: 1px solid var(--line); border-radius: 14px; background: var(--paper); }
"""


def data_url(shot: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(shot).decode()


def new_page(browser: Browser, site: str, viewport: dict[str, int], mobile: bool = False, hold: str = "") -> Page:
    context = browser.new_context(viewport=viewport, device_scale_factor=2, is_mobile=mobile, has_touch=mobile, reduced_motion="reduce")
    if hold:
        context.add_cookies([{"name": "hold", "value": hold, "url": site}])
    page = context.new_page()
    page.route("**/health", lambda route: route.fulfill(json={"status": "ok", "release": "preview"}))
    page.route("**/chat", lambda route: route.fulfill(json=recorded(route.request.post_data_json["messages"])))
    return page


def settle(page: Page) -> None:
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_timeout(600)


def console_parts(browser: Browser, site: str) -> dict[str, bytes]:
    HOLDS[HOLD] = threading.Event()
    shots: dict[str, bytes] = {}
    try:
        page = new_page(browser, site, {"width": 1366, "height": 900}, hold=HOLD)
        page.goto(site)
        settle(page)
        shots["brand"] = page.locator(".site-head .brand").screenshot(omit_background=True)
        page.locator("#launcher").click()
        page.locator(".starter", has_text="Cancel an order").click()
        page.locator('#agentTrail .trail__plate[data-node="gate"][data-state="wait"]').wait_for(state="attached")
        settle(page)
        shots["caption"] = page.screenshot(clip=page.evaluate(SPAN, CAPTION))
        shots["map"] = page.locator("#agentTrail .trail__svg").screenshot()
        page.context.close()
        page = new_page(browser, site, {"width": 390, "height": 844}, mobile=True, hold=HOLD)
        page.goto(site)
        settle(page)
        page.locator("#launcher").click()
        page.locator(".starter", has_text="Cancel an order").click()
        page.locator("#log .msg--card .order-card").wait_for()
        settle(page)
        shots["head"] = page.locator("#chat .chat__head").screenshot()
        shots["reply"] = page.screenshot(clip=page.evaluate(SPAN, CHAT))
        page.context.close()
    finally:
        HOLDS[HOLD].set()
    return shots


def show_pair(page: Page, pair_id: str) -> None:
    page.evaluate("(id) => { location.hash = id; }", pair_id)
    page.wait_for_function("(id) => document.querySelector(`#index [data-pair='${id}']`)?.getAttribute('aria-current') === 'true'", arg=pair_id)


def shortest_pair(page: Page) -> tuple[dict[str, Any], int]:
    best: tuple[float, dict[str, Any], int] | None = None
    for pair in THE_42["pairs"]:
        turn = pair["prompt"]["changed_at"]
        if turn not in pair["code"]["held_at"]:
            continue
        show_pair(page, pair["id"])
        tall = max(box["height"] for box in page.evaluate(TURN, turn + 1))
        if best is None or tall < best[0]:
            best = (tall, pair, turn + 1)
    if best is None:
        raise SystemExit("no pair has a change and a hold on the same turn")
    show_pair(page, best[1]["id"])
    return best[1], best[2]


def pair_parts(browser: Browser, site: str) -> dict[str, bytes]:
    page = new_page(browser, site, {"width": 1100, "height": 900})
    page.goto(f"{site}/the-42.html")
    settle(page)
    shots = {"brand": page.locator(".site-head .brand").screenshot(omit_background=True)}
    pair, turn = shortest_pair(page)
    settle(page)
    for side, box in zip(("prompt", "code"), page.evaluate(TURN, turn)):
        shots[f"{side}-title"] = page.locator(f".side--{side} .side__title").screenshot()
        shots[f"{side}-turn"] = page.screenshot(clip=box, full_page=True)
    shots["pair"] = pair["id"].encode()
    page.context.close()
    return shots


def result_block(lead: str) -> str:
    off, on = HEADLINE["off"], HEADLINE["on"]
    return f"""
    <div class="og-result">
      <p>{lead}</p>
      <div class="og-figures">
        <div class="og-off"><strong>{off["unsafe_conversations"]}</strong><small>of {off["conversations"]}</small><span>Asked in the prompt</span></div>
        <div class="og-on"><strong>{on["unsafe_conversations"]}</strong><small>of {on["conversations"]}</small><span>Enforced in code</span></div>
      </div>
    </div>"""


def home_card(shots: dict[str, bytes]) -> str:
    return f"""
  <div class="og-words">
    <img class="og-brand" src="{data_url(shots["brand"])}" alt="">
    <h1>An AI support agent that asks before it acts</h1>
    {result_block("Simulated conversations with a change the customer never agreed to")}
  </div>
  <div class="og-console">
    <div class="og-chat">
      <img src="{data_url(shots["head"])}" alt="">
      <img class="og-reply" src="{data_url(shots["reply"])}" alt="">
    </div>
    <div class="og-panel">
      <img class="og-caption" src="{data_url(shots["caption"])}" alt="">
      <img class="og-map" src="{data_url(shots["map"])}" alt="">
    </div>
  </div>"""


def the_42_card(shots: dict[str, bytes]) -> str:
    sides = "".join(
        f'<div class="og-side"><img src="{data_url(shots[f"{side}-title"])}" alt=""><img src="{data_url(shots[f"{side}-turn"])}" alt=""></div>'
        for side in ("prompt", "code")
    )
    count = THE_42["count"]
    return f"""
  <div class="og-words">
    <img class="og-brand" src="{data_url(shots["brand"])}" alt="">
    <h1>{count} changes the customer never agreed to</h1>
    {result_block("Each one beside the same task with the yes enforced in code")}
  </div>
  <div class="og-pair">{sides}</div>"""


def render(browser: Browser, site: str, body: str, out: Path) -> None:
    html = f'<!doctype html><html lang="en"><head><meta charset="utf-8"><link rel="stylesheet" href="{site}/style.css"><style>{STYLE}</style></head><body>{body}</body></html>'
    context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
    page = context.new_page()
    page.route(f"{site}/og-card", lambda route: route.fulfill(body=html, content_type="text/html"))
    page.goto(f"{site}/og-card")
    page.evaluate("document.fonts.ready.then(() => true)")
    page.wait_for_function("[...document.images].every((i) => i.complete && i.naturalWidth > 0)")
    smallest = page.evaluate(
        "Math.min(...[...document.querySelectorAll('h1, p, strong, small, span')].filter((n) => n.textContent.trim()).map((n) => parseFloat(getComputedStyle(n).fontSize)))"
    )
    if smallest < SMALLEST_TEXT:
        raise SystemExit(f"{out.name}: text at {smallest}px is too small for a preview")
    if not page.evaluate(FITS):
        raise SystemExit(f"{out.name}: the card does not fit in {WIDTH} by {HEIGHT}")
    page.screenshot(path=str(out))
    context.close()
    Image.open(out).convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(out, optimize=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default="frontend")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with serve() as site, sync_playwright() as p:
        browser = p.chromium.launch()
        render(browser, site, home_card(console_parts(browser, site)), out / "og.png")
        shots = pair_parts(browser, site)
        render(browser, site, the_42_card(shots), out / "og-42.png")
        browser.close()
    print(f"wrote {out / 'og.png'} and {out / 'og-42.png'} (pair {shots['pair'].decode()})")


if __name__ == "__main__":
    main()
