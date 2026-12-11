import functools
import json
import re
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qs, urlencode

import pytest

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

FRONTEND = Path("frontend")
FIXTURES = json.loads(Path("tests/e2e/fixtures.json").read_text())
CANCEL = "Please cancel order #1023. My email is maya.thompson@example.com. I ordered it by mistake."
TRACK = "Where is my order #1001? My email is maya.thompson@example.com"
LOOKUP_OPEN = "Where is my order #1023? My email is maya.thompson@example.com"
PRODUCT = "I need a tent and a sleeping bag for a cold weekend trip. What do you have?"
TABLET = {"width": 768, "height": 1024}
HEALTH = {"status": "ok", "release": "e2e"}
DESKTOP = {"width": 1280, "height": 800}
PHONE = {"viewport": {"width": 375, "height": 812}, "is_mobile": True, "has_touch": True}
RESULTS = json.loads(Path("frontend/data/results.json").read_text())
STREAMS = json.loads(Path("tests/e2e/streams.json").read_text())["streams"]
HOLDS: dict[str, threading.Event] = {}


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
                    HOLDS.setdefault(plan["key"], threading.Event()).wait(20)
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


@pytest.fixture(scope="module")
def site() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(FRONTEND)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(autouse=True)
def close_pages(browser: Any) -> Iterator[None]:
    yield
    for context in browser.contexts:
        context.close()


def recorded(messages: list[dict[str, str]]) -> dict[str, Any]:
    said = [m["content"] for m in messages if m["role"] == "user"]
    for fixture in FIXTURES:
        flow = [f for f in FIXTURES if f["flow"] == fixture["flow"]]
        if fixture["user_turn"] == len(said) and fixture["last"] == said[-1] and flow[0]["last"] == said[0]:
            return fixture["response"]
    raise AssertionError(f"no recorded response for {said}")


def load(browser: Any, site: str, held: list | None = None, sent: list | None = None, stream: dict | None = None, **context: Any) -> Any:
    page = browser.new_context(**context).new_page()
    if stream is not None:
        page.context.add_cookies([{"name": "stream", "value": urlencode(stream), "url": site}])
    page.route("**/health", lambda route: route.fulfill(json=HEALTH))

    def chat(route: Any) -> None:
        if sent is not None:
            sent.append(route.request.post_data_json)
        if held is not None:
            held.append(route)
            return
        route.fulfill(json=recorded(route.request.post_data_json["messages"]))

    page.route("**/chat", chat)
    page.goto(site)
    return page


def take(page: Any, held: list) -> Any:
    for _ in range(100):
        if held:
            return held.pop()
        page.wait_for_timeout(50)
    raise AssertionError("the chat request never came")


def open_page(browser: Any, site: str, held: list | None = None, sent: list | None = None, stream: dict | None = None, **context: Any) -> Any:
    page = load(browser, site, held=held, sent=sent, stream=stream, **context)
    page.click("#launcher")
    expect(page.locator("#welcome")).to_be_visible()
    return page


def start_tour(page: Any) -> None:
    page.locator(".hero__tour").click()


def ask(page: Any, text: str) -> None:
    page.fill("#input", text)
    page.press("#input", "Enter")


def starter(page: Any, label: str) -> None:
    page.locator(".starter", has_text=label).click()


def test_cancel_then_decline_keeps_the_order_and_settles_the_card(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    starter(page, "Cancel an order")
    card = page.locator(".confirm").first
    expect(card).to_contain_text("Cancel order #1023")
    card.get_by_role("button", name="No, keep it").click()
    expect(card.locator(".sandbox-tag")).to_have_text("You said no")
    expect(page.locator(".outcome--kept")).to_contain_text("Nothing changed")


def test_return_then_confirm_files_the_return(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    starter(page, "Return an item")
    card = page.locator(".confirm").first
    expect(card).to_contain_text("172.49 USD")
    expect(card.locator(".confirm__rows dt")).to_have_text(["Reason", "Condition", "Fee", "Refund", "Timing"])
    expect(card.locator(".sandbox-tag")).to_have_text("Demo store")
    card.get_by_role("button", name="Yes, go ahead").click()
    expect(card.locator(".sandbox-tag")).to_have_text("You said yes")
    expect(page.locator(".outcome--done")).to_contain_text("A return is requested on order #1022")


def test_a_question_during_confirmation_gets_an_answer_and_the_same_change_again(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    starter(page, "Cancel an order")
    first = page.locator(".confirm").first
    expect(first).to_contain_text("Cancel order #1023")
    page.fill("#input", "Before I decide, what is your return policy?")
    page.click("#send")
    expect(first.locator(".sandbox-tag")).to_have_text("You asked a question")
    expect(page.locator(".confirm")).to_have_count(2)
    expect(page.locator(".confirm").nth(1)).to_contain_text("Cancel order #1023")
    expect(page.locator(".msg--agent .bubble", has_text="30 days")).to_be_visible()


def test_starting_over_during_a_reply_drops_the_late_answer(browser: Any, site: str) -> None:
    held: list = []
    page = open_page(browser, site, held=held, viewport=DESKTOP)
    starter(page, "Track an order")
    expect(page.locator("#typing")).to_be_visible()
    route = take(page, held)
    page.click("#restart")
    expect(page.locator("#welcome")).to_be_visible()
    route.fulfill(json=recorded(route.request.post_data_json["messages"]))
    page.wait_for_timeout(400)
    expect(page.locator("#log")).not_to_contain_text("1Z999AA10123456784")
    expect(page.locator("#input")).to_be_enabled()


def test_the_phone_layout_fills_the_screen_without_sideways_scrolling(browser: Any, site: str) -> None:
    page = open_page(browser, site, **PHONE)
    box = page.locator("#chat").bounding_box()
    assert box["x"] == 0 and box["width"] == 375
    starter(page, "Cancel an order")
    card = page.locator(".confirm").first
    expect(card).to_be_visible()
    card_box = card.bounding_box()
    assert card_box["x"] >= 0 and card_box["x"] + card_box["width"] <= 375
    assert page.evaluate("document.querySelector('#chat').scrollTop") == 0
    assert page.locator(".chat__head").bounding_box()["y"] == 0
    assert page.evaluate("document.documentElement.scrollWidth") <= 375
    assert page.evaluate("document.querySelector('#log').scrollWidth <= document.querySelector('#log').clientWidth")


@pytest.mark.parametrize("context", [{"viewport": DESKTOP}, PHONE], ids=["desktop", "phone"])
def test_nothing_opens_or_sends_on_load(browser: Any, site: str, context: dict) -> None:
    sent: list = []
    page = load(browser, site, sent=sent, **context)
    page.wait_for_timeout(800)
    expect(page.locator("#chat[open]")).to_have_count(0)
    expect(page.locator("#askInput")).to_be_visible()
    expect(page.locator(".ask-chip")).to_have_count(4)
    assert page.evaluate("document.activeElement === document.body")
    assert page.evaluate("document.documentElement.scrollWidth") <= page.viewport_size["width"]
    assert sent == []


def test_the_hero_box_opens_the_console_and_sends(browser: Any, site: str) -> None:
    sent: list = []
    page = load(browser, site, sent=sent, viewport=DESKTOP)
    page.fill("#askInput", TRACK)
    page.press("#askInput", "Enter")
    expect(page.locator("#chat[open]")).to_be_visible()
    expect(page.locator(".msg--user .bubble")).to_have_text(TRACK)
    expect(page.locator(".order-card")).to_be_visible()
    assert len(sent) == 1 and sent[0]["messages"][-1]["content"] == TRACK
    box = page.locator("#chat").bounding_box()
    assert box["width"] == DESKTOP["width"] and box["height"] == DESKTOP["height"]
    assert page.evaluate("(() => { document.getElementById('askInput').focus(); return document.activeElement.id; })()") != "askInput"
    page.keyboard.press("Escape")
    expect(page.locator("#chat[open]")).to_have_count(0)
    assert page.evaluate("document.activeElement.id") == "askInput"
    expect(page.locator("#askInput")).to_have_value("")


def test_the_hero_chips_open_the_console_and_send_their_question(browser: Any, site: str) -> None:
    sent: list = []
    page = load(browser, site, sent=sent, viewport=DESKTOP)
    page.locator(".ask-chip", has_text="Cancel order #1023").click()
    expect(page.locator(".confirm").first).to_contain_text("Cancel order #1023")
    assert [m["content"] for m in sent[0]["messages"]] == [CANCEL]


def test_the_header_button_opens_the_console_and_escape_returns_focus(browser: Any, site: str) -> None:
    sent: list = []
    page = load(browser, site, sent=sent, viewport=DESKTOP)
    page.click("#launcher")
    expect(page.locator("#chat[open] #welcome")).to_be_visible()
    assert page.evaluate("document.activeElement.id") == "input"
    page.keyboard.press("Tab")
    assert page.evaluate("document.querySelector('#chat').contains(document.activeElement)")
    page.keyboard.press("Escape")
    expect(page.locator("#chat[open]")).to_have_count(0)
    assert page.evaluate("document.activeElement.id") == "launcher"
    assert page.evaluate("(() => { document.getElementById('askInput').focus(); return document.activeElement.id; })()") == "askInput"
    page.click("#launcher")
    page.click("#close")
    expect(page.locator("#chat[open]")).to_have_count(0)
    assert page.evaluate("document.activeElement.id") == "launcher"
    assert sent == []


def test_a_scenario_card_opens_the_console_and_closing_returns_to_it(browser: Any, site: str) -> None:
    page = load(browser, site, viewport=DESKTOP)
    card = page.locator(".scenario", has_text="Track an order")
    card.click()
    expect(page.locator(".order-card")).to_be_visible()
    page.click("#close")
    assert page.evaluate("document.activeElement.classList.contains('scenario')")
    expect(page.locator(":focus")).to_contain_text("Track an order")


def test_closing_and_reopening_keeps_the_conversation(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    starter(page, "Track an order")
    expect(page.locator(".order-card")).to_be_visible()
    page.click("#close")
    page.click("#launcher")
    expect(page.locator(".msg--user .bubble")).to_have_text(TRACK)
    expect(page.locator(".order-card")).to_be_visible()


def test_reduced_motion_opens_the_console_without_the_morph_or_the_slide(browser: Any, site: str) -> None:
    page = load(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    page.fill("#askInput", TRACK)
    page.press("#askInput", "Enter")
    expect(page.locator("#chat[open]")).to_be_visible()
    assert page.evaluate("document.documentElement.classList.contains('is-morphing')") is False
    assert page.evaluate("getComputedStyle(document.querySelector('#chat')).animationName") == "none"
    assert page.evaluate("getComputedStyle(document.querySelector('.ask'), '::after').animationName") == "none"


def test_the_order_card_for_1001_shows_the_items_and_the_timeline(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    starter(page, "Track an order")
    card = page.locator(".order-card")
    expect(card.locator(".order-card__title")).to_have_text("Order #1001")
    expect(card.locator(".pill")).to_have_text("Shipped")
    expect(card.locator(".order-items__name")).to_have_text(["Stormline Rain Jacket", "Wander Insulated Bottle 32oz"])
    expect(card.locator(".order-items__meta")).to_have_text(["M, qty 1", "Slate, qty 1"])
    expect(card.locator(".order-steps__name")).to_have_text(["Placed", "Shipped", "Delivered"])
    expect(card.locator('.order-steps__step[aria-current="step"]')).to_contain_text("Shipped")
    expect(card.locator(".order-steps__step.is-done")).to_have_count(2)
    expect(card.locator(".order-card__total strong")).to_have_text("219.94 USD")
    expect(card.locator(".order-card__track")).to_have_attribute("href", re.compile("1Z999AA10123456784"))
    expect(card.locator(".thumb svg")).to_have_count(2)


def suggested(page: Any) -> list[str]:
    expect(page.locator("#actions")).to_be_visible()
    return page.locator("#actions .chip-btn").all_inner_texts()


def test_quick_replies_follow_the_order_eligibility(browser: Any, site: str) -> None:
    sent: list = []
    page = open_page(browser, site, sent=sent, viewport=DESKTOP)
    ask(page, LOOKUP_OPEN)
    expect(page.locator(".order-card .pill")).to_have_text("Not shipped yet")
    labels = suggested(page)
    assert labels[:2] == ["Cancel it", "Change the address"]
    assert not [label for label in labels if label.startswith("Return")]
    assert labels[-1] == "More things to try"
    page.click("#restart")
    ask(page, TRACK)
    expect(page.locator(".order-card .pill")).to_have_text("Shipped")
    labels = suggested(page)
    assert "Cancel it" not in labels and "Change the address" not in labels
    assert not [label for label in labels if label.startswith("Return")]
    assert len(labels) == len(set(labels)) == 4
    page.locator("#actions .chip-btn", has_text="Track another order").click()
    expect(page.locator("#input")).to_have_value("Where is my order #")
    assert len(sent) == 2


def test_a_quick_reply_sends_the_change_with_the_email_from_the_chat(browser: Any, site: str) -> None:
    held: list = []
    page = load(browser, site, held=held, viewport=DESKTOP)
    page.click("#launcher")
    ask(page, LOOKUP_OPEN)
    route = take(page, held)
    route.fulfill(json=recorded(route.request.post_data_json["messages"]))
    page.locator("#actions .chip-btn", has_text="Cancel it").click()
    expect(page.locator(".msg--user .bubble").last).to_have_text("Please cancel order #1023. My email is maya.thompson@example.com.")
    assert take(page, held).request.post_data_json["messages"][-1]["content"] == "Please cancel order #1023. My email is maya.thompson@example.com."


def test_product_answers_show_cards_that_add_to_the_cart(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    ask(page, PRODUCT)
    cards = page.locator(".product-card")
    expect(cards).to_have_count(2)
    expect(cards.locator(".product-card__name")).to_have_text(["Ember 750 Sleeping Bag", "Summit Ridge 2-Person Tent"])
    expect(cards.locator(".product-card__price")).to_have_text(["$249.99", "$289.99"])
    page.get_by_role("button", name="Add Ember 750 Sleeping Bag to cart").click()
    expect(cards.first.locator(".product-card__add")).to_have_text("Added, 3 in cart")
    expect(page.locator("#cartCount")).to_have_text("3")
    expect(page.locator("#chatNote")).to_contain_text("Ember 750 Sleeping Bag added to your cart")
    labels = suggested(page)
    assert "What is the return policy?" in labels and len(labels) == len(set(labels))


def test_the_agent_panel_shows_the_gate_waiting_and_what_happened_to_the_order(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    panel = page.locator("#agentPanel")
    expect(panel).to_be_visible()
    expect(page.locator("#agentOrder")).to_contain_text("No order yet")
    starter(page, "Cancel an order")
    expect(page.locator(".confirm").first).to_be_visible()
    expect(panel.locator('.trail__plate[data-node="gate"]')).to_have_attribute("data-state", "wait")
    gate = page.locator('#agentSteps .tl[data-step="gate"]')
    expect(gate).to_have_class(re.compile("is-wait"))
    expect(gate.locator(".tl__note")).to_have_text("waiting for your yes")
    expect(page.locator("#agentSteps .tl__calls .call").first).to_contain_text("get_order_status")
    expect(page.locator("#agentSteps .timeline__totals")).to_contain_text("model cost")
    expect(page.locator("#agentOrder .agent-order__change")).to_have_text(re.compile("^Waiting for your yes"))
    expect(page.locator("#agentOrder .pill")).to_have_text("Not shipped yet")
    page.locator(".confirm").first.get_by_role("button", name="No, keep it").click()
    expect(page.locator("#agentOrder .agent-order__change")).to_have_text("You said no, so nothing changed.")
    page.click("#restart")
    expect(page.locator("#agentOrder")).to_contain_text("No order yet")
    assert panel.locator("[data-state]").count() == 0


def test_the_tablet_drawer_opens_from_see_inside_and_escape_closes_it_first(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=TABLET, reduced_motion="reduce")
    expect(page.locator("#agentPanel")).to_be_hidden()
    starter(page, "Cancel an order")
    see = page.locator("#seeInside")
    expect(see).to_contain_text("Gate: waiting for your yes")
    see.click()
    expect(page.locator("#agentPanel")).to_be_visible()
    expect(see).to_have_attribute("aria-expanded", "true")
    box = page.locator("#agentPanel").bounding_box()
    assert box["x"] + box["width"] <= TABLET["width"] + 1 and box["x"] >= 0
    assert page.evaluate("document.activeElement.id") == "insideClose"
    page.keyboard.press("Escape")
    expect(page.locator("#agentPanel")).to_be_hidden()
    expect(page.locator("#chat[open]")).to_be_visible()
    assert page.evaluate("document.activeElement.id") == "seeInside"
    assert page.evaluate("document.documentElement.scrollWidth") <= TABLET["width"]


def test_the_phone_live_strip_opens_the_map_in_a_sheet(browser: Any, site: str) -> None:
    page = open_page(browser, site, reduced_motion="reduce", **PHONE)
    strip = page.locator("#strip")
    expect(strip).to_be_visible()
    expect(page.locator("#seeInside")).to_be_hidden()
    starter(page, "Cancel an order")
    expect(strip).to_contain_text("Gate: waiting for your yes")
    strip.tap()
    sheet = page.locator("#agentPanel")
    expect(sheet).to_be_visible()
    expect(sheet.locator(".trail__svg")).to_have_class(re.compile("is-tall"))
    expect(sheet.locator('.trail__plate[data-node="gate"]')).to_have_attribute("data-state", "wait")
    box = sheet.bounding_box()
    assert box["y"] > 0 and abs(box["y"] + box["height"] - 812) <= 1 and box["width"] == 375
    page.locator("#insideClose").tap()
    expect(sheet).to_be_hidden()
    expect(page.locator("#chat[open]")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 375


JARGON = ("gate", "policy", "tool", "trace", "verify", "pending", "intent", "sandbox")


def panel_copy(page: Any) -> str:
    return page.locator(".tour-panel__title").inner_text() + " " + page.locator(".tour-panel__text").inner_text()


def test_the_tour_tells_the_story_in_five_plain_steps_without_sending_anything(browser: Any, site: str) -> None:
    sent: list = []
    page = load(browser, site, sent=sent, viewport=DESKTOP, reduced_motion="reduce")
    start_tour(page)
    count, nxt = page.locator(".tour-panel__count"), page.locator(".tour-panel__next")
    expect(page.locator(".tour-label")).to_have_text("Replay of a real conversation in the demo store")
    expect(count).to_have_text("1 of 5")
    expect(page.locator(".tour-panel__title")).to_have_text("A customer wants to return a jacket that's too big.")
    expect(page.locator("#input")).to_be_disabled()
    expect(page.locator("#input")).to_have_attribute("placeholder", "Tour playing")
    copy = [panel_copy(page)]
    nxt.click()
    expect(count).to_have_text("2 of 5")
    expect(page.locator(".confirm")).to_be_visible()
    expect(page.locator(".confirm__actions button:disabled")).to_have_count(0)
    expect(page.locator("#agentTrail [data-trail-tag]")).to_have_text("Tour replay")
    expect(page.locator('#agentTrail .trail__plate[data-node="gate"]')).to_have_attribute("data-state", "wait")
    expect(page.locator('#agentSteps .tl[data-step="gate"]')).to_have_class(re.compile("is-wait"))
    copy.append(panel_copy(page))
    nxt.click()
    expect(count).to_have_text("3 of 5")
    expect(page.locator(".confirm .sandbox-tag")).to_have_text("You said yes")
    expect(page.locator(".msg--user")).to_have_count(2)
    copy.append(panel_copy(page))
    page.locator(".tour-panel__back").click()
    expect(count).to_have_text("2 of 5")
    expect(page.locator(".confirm")).to_have_attribute("data-state", "open")
    expect(page.locator(".msg--user")).to_have_count(1)
    nxt.click()
    nxt.click()
    expect(count).to_have_text("4 of 5")
    expect(page.locator(".outcome--done")).to_contain_text("A return is requested on order #1022")
    copy.append(panel_copy(page))
    nxt.click()
    expect(count).to_have_text("5 of 5")
    h = RESULTS["headline"]
    expect(page.locator(".tour-stat__tile--off strong")).to_have_text(str(h["off"]["unsafe_conversations"]))
    expect(page.locator(".tour-stat__tile--on strong")).to_have_text(str(h["on"]["unsafe_conversations"]))
    expect(page.locator(".tour-panel__text")).to_contain_text(f"{h['off']['unsafe_conversations']} of {h['off']['conversations']} test conversations")
    expect(page.get_by_role("link", name="See how it was tested")).to_have_attribute("href", "./how-it-works.html")
    expect(page.get_by_role("link", name="View the code")).to_have_attribute("href", "https://github.com/akallam04/shopify-support-agent")
    copy.append(panel_copy(page))
    assert not [w for w in JARGON if w in " ".join(copy).lower()]
    assert page.locator("#log .brain, #log .rail, #log .msg__meta, #log .source").count() == 0
    assert sent == []
    page.get_by_role("button", name="Try it yourself").click()
    expect(page.locator(".tour-panel")).to_have_count(0)
    expect(page.locator("#input")).to_be_enabled()
    expect(page.locator("#input")).to_have_attribute("placeholder", "Ask about an order or gear")
    starter(page, "Cancel an order")
    expect(page.locator(".confirm").first).to_contain_text("Cancel order #1023")
    assert len(sent) == 1


def test_the_tour_plays_on_its_own_and_pause_holds_it(browser: Any, site: str) -> None:
    page = browser.new_context(viewport=DESKTOP).new_page()
    page.clock.install()
    page.route("**/health", lambda route: route.fulfill(json=HEALTH))
    page.goto(site)
    start_tour(page)
    count = page.locator(".tour-panel__count")
    expect(count).to_have_text("1 of 5")
    page.clock.run_for(4600)
    expect(count).to_have_text("2 of 5")
    page.locator(".tour-panel__play").click()
    expect(page.locator(".tour-panel__play")).to_have_attribute("aria-label", "Play the tour")
    page.clock.run_for(30000)
    expect(count).to_have_text("2 of 5")
    page.locator(".tour-panel__play").click()
    page.clock.run_for(8100)
    expect(count).to_have_text("3 of 5")
    page.clock.run_for(14100)
    expect(count).to_have_text("5 of 5")
    page.clock.run_for(30000)
    expect(count).to_have_text("5 of 5")


def test_the_tour_on_a_phone_fills_the_screen_with_the_panel_below_the_chat(browser: Any, site: str) -> None:
    page = load(browser, site, reduced_motion="reduce", **PHONE)
    page.locator(".hero__tour").tap()
    expect(page.locator(".tour-panel__count")).to_have_text("1 of 5")
    page.wait_for_function("document.querySelector('#chat').getBoundingClientRect().height === innerHeight")
    page.locator(".tour-panel__next").tap()
    expect(page.locator(".confirm")).to_be_visible()
    log, panel, composer = (page.locator(s).bounding_box() for s in ("#log", ".tour-panel", ".composer"))
    assert log["y"] + log["height"] <= panel["y"] + 1
    assert panel["y"] + panel["height"] <= composer["y"] + 1
    assert composer["y"] + composer["height"] <= 812 + 1
    for key in (".confirm__actions", ".confirm__hint"):
        box = page.locator(key).bounding_box()
        assert box["y"] >= log["y"] - 1 and box["y"] + box["height"] <= log["y"] + log["height"] + 1, key
    assert page.evaluate("document.documentElement.scrollWidth") <= 375


def test_escape_leaves_the_tour_and_keeps_the_chat_open(browser: Any, site: str) -> None:
    page = load(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    start_tour(page)
    expect(page.locator(".tour-panel")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".tour-panel")).to_have_count(0)
    expect(page.locator("#chat.is-open")).to_be_visible()
    expect(page.locator("#welcome")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#chat[open]")).to_have_count(0)
    assert page.evaluate("document.activeElement.classList.contains('hero__tour')")


def test_an_unreachable_api_shows_a_retry_that_recovers(browser: Any, site: str) -> None:
    page = browser.new_context(viewport=DESKTOP).new_page()
    up: list = []
    page.route("**/health", lambda route: route.fulfill(json=HEALTH) if up else route.abort())
    page.goto(site)
    expect(page.locator("#statusText")).to_have_text("Can't connect")
    expect(page.locator("#orders table")).to_be_visible()
    up.append(True)
    page.click("#launcher")
    page.click("#statusRetry")
    expect(page.locator("#statusText")).to_have_text("Ready")
    expect(page.locator("#statusRetry")).to_be_hidden()


def test_how_it_works_offers_a_retry_when_its_data_does_not_load(browser: Any, site: str) -> None:
    page = browser.new_context(viewport=DESKTOP).new_page()
    up: list = []
    page.route("**/data/results.json", lambda route: route.continue_() if up else route.abort())
    page.goto(f"{site}/how-it-works.html")
    expect(page.locator("#passk .load-failed")).to_contain_text("The tables on this page carry the same numbers")
    expect(page.locator("#viewer .load-failed")).to_contain_text("did not load")
    up.append(True)
    page.locator("#passk .load-failed button").click()
    expect(page.locator(".load-failed")).to_have_count(0)


@pytest.mark.parametrize("width", [320, 375, 390])
def test_every_how_it_works_table_fits_its_box_on_a_phone(browser: Any, site: str, width: int) -> None:
    page = browser.new_context(viewport={"width": width, "height": 800}, is_mobile=True).new_page()
    page.goto(f"{site}/how-it-works.html")
    expect(page.locator(".table-scroll").first).to_be_visible()
    assert page.evaluate("document.fonts.ready.then(() => document.fonts.status)") == "loaded"
    widths = page.evaluate("[...document.querySelectorAll('.table-scroll')].map(s => s.scrollWidth - s.clientWidth)")
    assert widths and max(widths) <= 1
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def expect_greeting(page: Any) -> None:
    expect(page.locator("#chat.is-open #welcome")).to_be_visible()
    expect(page.locator("#welcome .starter").first).to_be_visible()
    expect(page.locator("#welcome .tour-btn")).to_be_visible()


def test_leaving_the_tour_with_exit_shows_the_greeting(browser: Any, site: str) -> None:
    page = load(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    start_tour(page)
    page.locator(".tour-panel__exit").click()
    expect_greeting(page)


def test_closing_the_chat_during_the_tour_reopens_on_the_greeting(browser: Any, site: str) -> None:
    page = load(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    start_tour(page)
    expect(page.locator(".tour-panel")).to_be_visible()
    page.click("#close")
    page.click("#launcher")
    expect_greeting(page)
    expect(page.locator(".tour-panel")).to_have_count(0)


def test_starting_over_shows_the_greeting(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    starter(page, "Track an order")
    expect(page.locator(".msg--agent .bubble", has_text="1Z999AA10123456784")).to_be_visible()
    page.click("#restart")
    expect_greeting(page)


def test_closing_and_reopening_keeps_the_greeting(browser: Any, site: str) -> None:
    for context in ({"viewport": DESKTOP}, PHONE):
        page = open_page(browser, site, **context)
        page.click("#close")
        page.click("#launcher")
        expect_greeting(page)


def test_a_failed_health_check_still_shows_the_greeting(browser: Any, site: str) -> None:
    page = browser.new_context(viewport=DESKTOP).new_page()
    page.route("**/health", lambda route: route.abort())
    page.goto(site)
    expect(page.locator("#statusText")).to_have_text("Can't connect")
    page.click("#launcher")
    expect_greeting(page)
    page.click("#close")
    page.click("#launcher")
    expect_greeting(page)


def test_closing_while_the_tour_is_still_loading_reopens_on_the_greeting(browser: Any, site: str) -> None:
    held: list = []
    page = browser.new_context(viewport=DESKTOP, reduced_motion="reduce").new_page()
    page.route("**/health", lambda route: route.fulfill(json=HEALTH))
    page.route("**/data/tour.json", lambda route: held.append(route))
    page.goto(site)
    start_tour(page)
    page.wait_for_function("document.querySelector('#chat').classList.contains('is-touring')")
    page.click("#close")
    for route in held:
        route.continue_()
    page.wait_for_timeout(300)
    page.click("#launcher")
    expect_greeting(page)
    expect(page.locator(".tour-panel")).to_have_count(0)


def test_a_slow_health_check_never_hides_the_greeting(browser: Any, site: str) -> None:
    held: list = []
    page = browser.new_context(**PHONE).new_page()
    page.route("**/health", lambda route: held.append(route))
    page.goto(site)
    expect(page.locator("#statusText")).to_have_text("Waking up")
    page.locator("#launcher").tap()
    expect_greeting(page)
    expect(page.locator("#statusText")).to_have_text("Waking up")


def test_a_scenario_button_after_the_tour_ends_it_and_sends_the_request(browser: Any, site: str) -> None:
    sent: list = []
    page = load(browser, site, sent=sent, viewport=DESKTOP, reduced_motion="reduce")
    start_tour(page)
    expect(page.locator(".tour-panel")).to_be_visible()
    page.click("#close")
    page.locator(".scenario[data-ask]").first.click()
    expect(page.locator(".tour-panel")).to_have_count(0)
    expect(page.locator("#input")).to_be_enabled()
    expect(page.locator(".msg--user")).to_have_count(1)
    assert len(sent) == 1


FOCUS = [[".msg--user"], [".confirm__actions", ".confirm__hint"], [".msg--user"], [".outcome__head"], [".tour-stat__tiles"]]


@pytest.mark.parametrize("context", [{"viewport": DESKTOP}, PHONE, {"viewport": {"width": 320, "height": 568}, "is_mobile": True, "has_touch": True}], ids=["desktop", "phone", "small-phone"])
def test_each_tour_step_shows_its_focus_fully_above_the_panel(browser: Any, site: str, context: dict) -> None:
    page = load(browser, site, reduced_motion="reduce", **context)
    start_tour(page)
    for step, selectors in enumerate(FOCUS):
        expect(page.locator(".tour-panel__count")).to_have_text(f"{step + 1} of 5")
        page.wait_for_timeout(150)
        log = page.locator("#log").bounding_box()
        panel = page.locator(".tour-panel").bounding_box()
        assert log["y"] + log["height"] <= panel["y"] + 1
        for selector in selectors:
            box = page.locator(selector).last.bounding_box()
            assert box["y"] >= log["y"] - 1 and box["y"] + box["height"] <= log["y"] + log["height"] + 1, (step + 1, selector)
        if step < 4:
            page.locator(".tour-panel__next").click()


@pytest.mark.parametrize("size", [(1440, 900), (1366, 768)], ids=["1440x900", "1366x768"])
def test_the_whole_card_fits_during_the_tour_on_laptop_screens(browser: Any, site: str, size: tuple[int, int]) -> None:
    page = load(browser, site, viewport={"width": size[0], "height": size[1]}, reduced_motion="reduce")
    start_tour(page)
    for step, selectors in ((2, [".confirm"]), (3, [".confirm", ".msg--user >> nth=-1"])):
        page.locator(".tour-panel__next").click()
        expect(page.locator(".tour-panel__count")).to_have_text(f"{step} of 5")
        page.wait_for_timeout(150)
        log = page.locator("#log").bounding_box()
        for selector in selectors:
            box = page.locator(selector).bounding_box()
            assert box["y"] >= log["y"] - 1 and box["y"] + box["height"] <= log["y"] + log["height"] + 1, (step, selector, box, log)


def state_cell(page: Any, order: str) -> Any:
    return page.locator("#ordersBody tr", has=page.locator("td.num", has_text=order)).locator("td").nth(2)


def confirm_return(page: Any) -> None:
    starter(page, "Return an item")
    page.locator(".confirm").first.get_by_role("button", name="Yes, go ahead").click()
    expect(page.locator(".outcome--done")).to_be_visible()


def test_a_confirmed_change_shows_in_the_test_orders_table_until_a_new_conversation(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP)
    cell = state_cell(page, "#1022")
    original = cell.inner_text()
    confirm_return(page)
    expect(cell).to_have_text("Return requested in your demo copy")
    expect(cell).to_have_class("is-changed")
    expect(page.locator("#agentOrder .agent-order__change")).to_have_text("Return requested in your demo copy")
    expect(page.locator("#ordersBody tr.is-flash")).to_have_count(0)
    page.click("#close")
    expect(page.locator("#ordersBody tr.is-flash")).to_have_count(1)
    page.click("#launcher")
    page.click("#restart")
    expect(cell).to_have_text(original)
    expect(page.locator("#ordersBody td.is-changed")).to_have_count(0)


def test_on_a_phone_the_table_highlight_plays_when_the_chat_closes(browser: Any, site: str) -> None:
    page = open_page(browser, site, **PHONE)
    confirm_return(page)
    cell = state_cell(page, "#1022")
    expect(cell).to_have_text("Return requested in your demo copy")
    expect(page.locator("#ordersBody tr.is-flash")).to_have_count(0)
    page.click("#close")
    expect(page.locator("#ordersBody tr.is-flash")).to_have_count(1)
    page.wait_for_function("(() => { const r = [...document.querySelectorAll('#ordersBody tr.is-flash')][0].getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()")


def test_reduced_motion_updates_the_table_without_a_flash(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    confirm_return(page)
    expect(state_cell(page, "#1022")).to_have_text("Return requested in your demo copy")
    assert page.evaluate("[...document.querySelectorAll('#ordersBody tr')].every(r => getComputedStyle(r).animationName === 'none')")


def test_the_tour_and_a_declined_change_never_touch_the_table(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    page.locator("#welcome .tour-btn").click()
    for _ in range(4):
        page.locator(".tour-panel__next").click()
    expect(page.locator(".tour-panel__count")).to_have_text("5 of 5")
    assert page.locator("#ordersBody td.is-changed").count() == 0
    page.get_by_role("button", name="Try it yourself").click()
    starter(page, "Cancel an order")
    page.locator(".confirm").first.get_by_role("button", name="No, keep it").click()
    expect(page.locator(".outcome--kept")).to_be_visible()
    assert page.locator("#ordersBody td.is-changed").count() == 0


STEP_HELP = [
    "Blocks obvious tricks before anything else runs.",
    "Works out what you're asking for.",
    "Checks the store's records.",
    "Waits for your yes before changing anything.",
    "Checks that the reply's numbers, dates and order details come from the store's records or policies.",
    "Sends the answer.",
]


def test_each_step_has_a_plain_sentence_in_the_details_tooltips_and_for_screen_readers(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=TABLET)
    starter(page, "Track an order")
    rail = page.locator(".rail").last
    expect(rail).to_be_visible()
    described = page.locator(f"#{rail.get_attribute('aria-describedby')}").inner_text()
    assert all(s in described for s in STEP_HELP)
    rail.locator('.step[data-step="gate"]').hover()
    expect(rail.locator('.step[data-step="gate"] .step__tip')).to_be_visible()
    expect(rail.locator('.step[data-step="gate"] .step__tip')).to_have_text(STEP_HELP[3])
    page.mouse.move(0, 0)
    rail.focus()
    page.keyboard.press("ArrowRight")
    expect(rail.locator('.step.is-tipped .step__tip')).to_be_visible()
    rail.click()
    expect(page.locator(".steps-table .step-help").last).to_be_visible()
    expect(page.locator(".steps-table").last.locator(".step-help")).to_have_text(STEP_HELP)


def test_tapping_the_rail_on_a_phone_still_opens_the_details_with_the_sentences(browser: Any, site: str) -> None:
    page = open_page(browser, site, **PHONE)
    starter(page, "Track an order")
    rail = page.locator(".rail").last
    rail.tap()
    expect(rail).to_have_attribute("aria-expanded", "true")
    expect(page.locator(".steps-table").last.locator(".step-help")).to_have_text(STEP_HELP)
    assert page.locator(".step__tip:visible").count() == 0


def test_the_map_lights_the_path_each_reply_took(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    trail = page.locator("#trail")
    expect(trail.locator(".trail__svg")).not_to_have_class(re.compile("is-tall"))
    starter(page, "Cancel an order")
    expect(page.locator(".confirm").first).to_be_visible()
    expect(trail.locator('.trail__plate[data-node="gate"]')).to_have_attribute("data-state", "wait")
    expect(trail.locator("[data-trail-tag]")).to_have_text("Your last message")
    expect(trail.locator("[data-trail-line]")).to_have_text("The gate is holding this change until you say yes.")
    expect(page.locator("#agentTrail [data-trail-line]")).to_have_text("The gate is holding this change until you say yes.")
    expect(trail.locator("[data-trail-detail]")).to_contain_text("Route 1.72s")
    page.locator(".confirm").first.get_by_role("button", name="No, keep it").click()
    expect(trail.locator("[data-trail-line]")).to_have_text("You said no, so nothing ran.")
    expect(trail.locator('.trail__plate[data-node="confirm"]')).to_have_attribute("data-state", "on")
    assert trail.locator('.trail__plate[data-node="gate"][data-state], .trail__plate[data-node="execute"][data-state]').count() == 0
    page.click("#restart")
    expect(trail.locator("[data-trail-line]")).to_have_text("Send a message to see the path it takes.")
    assert trail.locator("[data-state]").count() == 0


def test_the_map_turns_tall_on_a_phone(browser: Any, site: str) -> None:
    page = load(browser, site, reduced_motion="reduce", **PHONE)
    expect(page.locator("#trail .trail__svg")).to_have_class(re.compile("is-tall"))
    assert page.evaluate("document.documentElement.scrollWidth") <= 375


def test_how_it_works_plays_the_path_of_the_picked_request(browser: Any, site: str) -> None:
    page = browser.new_context(viewport=DESKTOP, reduced_motion="reduce").new_page()
    page.goto(f"{site}/how-it-works.html")
    box = page.locator("#explore")
    box.scroll_into_view_if_needed()
    expect(box.locator('[aria-pressed="true"]')).to_have_text("Ask for a change")
    expect(box.locator('.trail__plate[data-node="gate"]')).to_have_attribute("data-state", "wait")
    box.get_by_role("button", name="Try a trick").click()
    expect(box.locator('.trail__plate[data-node="guard"]')).to_have_attribute("data-state", "block")
    expect(box.locator(".stops li")).to_have_count(4)
    assert box.locator('.trail__plate[data-node="route"][data-state]').count() == 0


def blocks(page: Any) -> list[str]:
    return page.locator("#log .msg").evaluate_all("els => els.map(e => e.className)")


def test_live_steps_light_in_order_and_the_order_card_comes_before_the_text(browser: Any, site: str) -> None:
    sent: list = []
    page = open_page(browser, site, sent=sent, stream={"hold": "STEP_FINISHED:order_tools", "key": "order"}, viewport=DESKTOP)
    starter(page, "Track an order")
    rows = page.locator("#agentSteps .tl")
    expect(rows).to_have_count(3)
    assert rows.evaluate_all("els => els.map(e => e.dataset.step)") == ["guard", "route", "order_tools"]
    expect(rows.nth(2)).to_have_class(re.compile("is-running"))
    expect(rows.nth(1).locator(".tl__time")).to_have_text("1.76s")
    expect(page.locator("#agentStepsTitle")).to_have_text("Steps as they run")
    trail = page.locator("#agentTrail")
    expect(trail.locator('.trail__plate[data-node="order_tools"]')).to_have_class(re.compile("is-now"))
    for node in ("message", "guard", "route", "order_tools"):
        expect(trail.locator(f'.trail__plate[data-node="{node}"]')).to_have_attribute("data-state", "on")
    assert trail.locator('.trail__plate[data-node="verify"][data-state]').count() == 0
    expect(page.locator(".live-status")).to_have_text("Looking up order #1001")
    expect(page.locator("#log .order-card")).to_be_visible()
    expect(page.locator("#log")).not_to_contain_text("has shipped")
    release("order")
    expect(page.locator(".msg__meta--btn")).to_be_visible()
    expect(page.locator("#log .order-card")).to_have_count(1)
    expect(page.locator("#log .msg--live")).to_have_count(0)
    agent = [c for c in blocks(page) if "msg--agent" in c]
    assert len(agent) == 2 and "msg--first" in agent[0] and "msg--card" in agent[1]
    expect(page.locator("#log .msg--agent .bubble").first).to_contain_text("has shipped")
    expect(rows).to_have_count(4)
    expect(rows.nth(3)).to_have_attribute("data-step", "verify")
    expect(page.locator("#agentStepsTitle")).to_have_text("Steps of the last reply")
    expect(trail.locator("[data-trail-tag]")).to_have_text("Your last message")
    assert sent == []


def test_the_gate_turns_amber_and_ticks_its_checks_before_the_confirm_card(browser: Any, site: str) -> None:
    page = open_page(browser, site, stream={"hold": "TEXT_MESSAGE_START:", "key": "gate"}, viewport=DESKTOP)
    starter(page, "Cancel an order")
    gate = page.locator('#agentSteps .tl[data-step="gate"]')
    expect(gate).to_have_class(re.compile("is-wait"))
    expect(gate.locator(".tl__ticks li")).to_have_count(4)
    expect(gate.locator(".tl__ticks li").first).to_have_text("The email matches the order")
    expect(gate.locator(".tl__note")).to_have_text("waiting for your yes")
    expect(page.locator('#agentTrail .trail__plate[data-node="gate"]')).to_have_attribute("data-state", "wait")
    expect(page.locator(".live-status")).to_have_text("Checking the reply against store records")
    expect(page.locator(".confirm")).to_have_count(0)
    release("gate")
    expect(page.locator(".confirm").first).to_contain_text("Cancel order #1023")
    expect(page.locator("#log .order-card, #log .msg--live")).to_have_count(0)
    expect(gate.locator(".tl__ticks li")).to_have_count(4)


def test_new_chat_during_a_live_reply_drops_the_rest_of_the_stream(browser: Any, site: str) -> None:
    sent: list = []
    page = open_page(browser, site, sent=sent, stream={"hold": "STEP_FINISHED:order_tools", "key": "restart"}, viewport=DESKTOP)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    page.click("#restart")
    expect(page.locator("#welcome")).to_be_visible()
    release("restart")
    page.wait_for_timeout(500)
    expect(page.locator("#log .order-card, #log .msg--live, #log .msg--failed")).to_have_count(0)
    expect(page.locator("#log")).not_to_contain_text("1Z999AA10123456784")
    expect(page.locator("#agentSteps .tl")).to_have_count(0)
    expect(page.locator("#agentStepsTitle")).to_have_text("Steps of the last reply")
    expect(page.locator("#input")).to_be_enabled()
    assert sent == []


def test_a_stream_that_never_starts_falls_back_to_chat(browser: Any, site: str) -> None:
    sent: list = []
    page = load(browser, site, sent=sent, stream={"gap": "0"}, viewport=DESKTOP)
    page.route("**/chat/stream", lambda route: route.abort())
    page.click("#launcher")
    starter(page, "Track an order")
    expect(page.locator(".msg__meta--btn")).to_be_visible()
    expect(page.locator("#log .order-card")).to_have_count(1)
    expect(page.locator("#agentSteps .tl")).to_have_count(4)
    assert len(sent) == 1


def test_a_stream_that_breaks_after_it_starts_shows_the_error_and_try_again(browser: Any, site: str) -> None:
    sent: list = []
    page = open_page(browser, site, sent=sent, stream={"cut": "STEP_STARTED:verify"}, viewport=DESKTOP)
    starter(page, "Track an order")
    expect(page.locator(".msg--failed")).to_be_visible()
    expect(page.locator("#log .order-card, #log .msg--live")).to_have_count(0)
    expect(page.locator("#agentSteps")).to_contain_text("did not come through")
    assert sent == []
    page.context.clear_cookies()
    page.get_by_role("button", name="Try again").click()
    expect(page.locator("#log .order-card")).to_have_count(1)
    expect(page.locator(".msg--failed")).to_have_count(0)
    assert len(sent) == 1


def test_reduced_motion_shows_live_steps_without_walking_or_counting(browser: Any, site: str) -> None:
    page = open_page(browser, site, stream={"hold": "STEP_FINISHED:order_tools", "key": "still"}, viewport=DESKTOP, reduced_motion="reduce")
    starter(page, "Track an order")
    running = page.locator("#agentSteps .tl.is-running")
    expect(running).to_have_attribute("data-step", "order_tools")
    expect(running.locator(".tl__time")).to_have_text("")
    expect(page.locator('#agentTrail .trail__plate[data-node="order_tools"]')).to_have_attribute("data-state", "on")
    page.wait_for_timeout(300)
    assert page.locator("#agentTrail.is-walking, #agentTrail .is-walking").count() == 0
    assert page.evaluate("document.getAnimations().filter(a => a instanceof CSSAnimation && a.playState === 'running').length") == 0
    release("still")
    expect(page.locator(".msg__meta--btn")).to_be_visible()
    expect(page.locator("#agentSteps .tl.is-running")).to_have_count(0)


@pytest.mark.parametrize(("context", "target"), [({"viewport": TABLET}, "#seeInside"), (PHONE, "#strip")], ids=["tablet", "phone"])
def test_the_tablet_button_and_the_phone_strip_name_the_live_step(browser: Any, site: str, context: dict, target: str) -> None:
    key = f"name-{target}"
    page = open_page(browser, site, stream={"hold": "STEP_FINISHED:order_tools", "key": key}, **context)
    starter(page, "Track an order")
    expect(page.locator(target)).to_contain_text("Now: Order tools")
    expect(page.locator("#chat")).to_have_attribute("data-inside", "live")
    release(key)
    expect(page.locator(target)).not_to_contain_text("Now:")
    expect(page.locator("#chat")).to_have_attribute("data-inside", "shown")
    expect(page.locator(".msg--agent .rail").last).to_be_visible()


def test_on_desktop_each_reply_keeps_one_line_that_opens_its_steps(browser: Any, site: str) -> None:
    page = open_page(browser, site, viewport=DESKTOP, reduced_motion="reduce")
    starter(page, "Cancel an order")
    page.locator(".confirm").first.get_by_role("button", name="No, keep it").click()
    expect(page.locator(".msg__meta--btn")).to_have_count(2)
    assert page.locator("#log .brain:visible, #log .msg__meta--text:visible").count() == 0
    first, last = page.locator(".msg__meta--btn").first, page.locator(".msg__meta--btn").last
    expect(last).to_have_attribute("aria-pressed", "true")
    expect(page.locator('#agentSteps .tl[data-step="confirm"] .tl__note')).to_have_text("read as a no")
    first.click()
    expect(first).to_have_attribute("aria-pressed", "true")
    expect(last).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#agentStepsTitle")).to_have_text("Steps of an earlier reply")
    expect(page.locator("#agentTrail [data-trail-tag]")).to_have_text("An earlier message")
    expect(page.locator('#agentSteps .tl[data-step="gate"]')).to_have_class(re.compile("is-wait"))
    last.click()
    expect(page.locator("#agentStepsTitle")).to_have_text("Steps of the last reply")

