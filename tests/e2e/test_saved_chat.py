import json
from typing import Any

import pytest
from test_site import CANCEL, DESKTOP, FIXTURES, PHONE, PRODUCT, TRACK, recorded, starter

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

KEY = "aurora-chat"
RESET_NOTE = "This chat was idle for more than 30 minutes, so your copy of the store was reset to its starting state."
TRACK_REPLY = next(f["response"] for f in FIXTURES if f["flow"] == "track")
PRODUCT_REPLY = next(f["response"] for f in FIXTURES if f["flow"] == "product")
FAKE_CLIPBOARD = """
Object.defineProperty(Navigator.prototype, "clipboard", {
  configurable: true,
  get: () => ({ writeText: (text) => { window.copied = (window.copied || []).concat(text); return Promise.resolve(); } }),
});
"""


def visit(browser: Any, site: str, reply: Any = None, init: str = "", **context: Any) -> tuple[Any, list[dict[str, Any]]]:
    page = browser.new_context(**({"viewport": DESKTOP} | context)).new_page()
    if init:
        page.add_init_script(init)
    sent: list[dict[str, Any]] = []
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.errors = errors
    page.route("**/health", lambda route: route.fulfill(json={"status": "ok", "release": "e2e"}))

    def stream(route: Any) -> None:
        sent.append({"path": "stream", **route.request.post_data_json})
        route.fulfill(status=501, body="")

    def chat(route: Any) -> None:
        body = route.request.post_data_json
        sent.append({"path": "chat", **body})
        route.fulfill(json=(reply or (lambda b: recorded(b["messages"])))(body))

    page.route("**/chat/stream", stream)
    page.route("**/chat", chat)
    page.goto(site)
    return page, sent


def saved(page: Any) -> Any:
    raw = page.evaluate("(key) => sessionStorage.getItem(key)", KEY)
    return json.loads(raw) if raw else None


def open_chat(page: Any) -> None:
    page.locator("#launcher").click()
    expect(page.locator("#chat")).to_have_attribute("open", "")


def log_animations(page: Any) -> int:
    return page.evaluate("document.getAnimations().filter((a) => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('#log')).length")


def test_a_refresh_restores_the_chat_without_sending_and_opens_on_the_last_reply(browser: Any, site: str) -> None:
    page, sent = visit(browser, site)
    expect(page.locator("#launcherLabel")).to_have_text("Ask Aurora")
    open_chat(page)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    expect(page.locator("#launcherLabel")).to_have_text("Continue chat")
    before = saved(page)
    assert before["v"] == 1 and [t["text"] for t in before["turns"]] == [TRACK]
    assert [m["role"] for m in before["messages"]] == ["user", "assistant"]
    assert "session_state" not in before["turns"][0]["data"]
    stream_body = next(s for s in sent if s["path"] == "stream")
    assert stream_body["thread_id"] == before["thread"] and len(before["thread"]) == 24
    count = len(sent)
    page.reload()
    expect(page.locator("#launcherLabel")).to_have_text("Continue chat")
    page.wait_for_timeout(600)
    expect(page.locator("#chat")).not_to_have_attribute("open", "")
    assert len(sent) == count
    open_chat(page)
    expect(page.locator("#log .msg--user")).to_have_text([TRACK])
    expect(page.locator("#log .order-card")).to_be_visible()
    expect(page.locator("#welcome")).to_have_count(0)
    expect(page.locator("#agentStepsTitle")).to_have_text("Steps of the last reply")
    expect(page.locator("#agentSteps .tl").first).to_be_visible()
    expect(page.locator("#chat")).to_have_attribute("data-inside", "shown")
    expect(page.locator("#log .msg__meta--btn")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#log .bubble .w")).to_have_count(0)
    assert page.evaluate("(() => { const l = document.querySelector('#log'); return l.scrollTop + l.clientHeight >= l.scrollHeight - 2; })()")
    assert log_animations(page) == 0
    assert len(sent) == count and saved(page) == before
    assert page.errors == []


def test_a_restored_chat_continues_with_its_session_thread_and_open_card(browser: Any, site: str) -> None:
    page, sent = visit(browser, site)
    open_chat(page)
    starter(page, "Cancel an order")
    expect(page.locator(".confirm").first).to_contain_text("Cancel order #1023")
    before = saved(page)
    page.reload()
    open_chat(page)
    card = page.locator(".confirm").first
    expect(card).to_have_attribute("data-state", "open")
    expect(page.locator("#actions")).to_have_count(0)
    card.get_by_role("button", name="No, keep it").click()
    expect(page.locator(".outcome--kept")).to_contain_text("Nothing changed")
    expect(card.locator(".sandbox-tag")).to_have_text("You said no")
    last_stream = [s for s in sent if s["path"] == "stream"][-1]
    assert last_stream["thread_id"] == before["thread"]
    assert [m["content"] for m in last_stream["messages"]][:2] == [CANCEL, before["messages"][1]["content"]]
    after = saved(page)
    assert after["thread"] == before["thread"] and len(after["turns"]) == 2
    expect(page.locator("#log .msg__meta--btn")).to_have_count(2)
    expect(page.locator("#log .msg__meta--btn").last).to_have_attribute("aria-pressed", "true")
    page.reload()
    open_chat(page)
    expect(page.locator(".confirm").first.locator(".sandbox-tag")).to_have_text("You said no")
    expect(page.locator(".outcome--kept")).to_contain_text("Nothing changed")
    expect(page.locator(".confirm").first).not_to_have_attribute("data-state", "open")
    expect(page.locator(".confirm").first.locator(".confirm__actions")).to_be_hidden()


def test_new_chat_clears_the_saved_chat_and_starts_a_new_thread(browser: Any, site: str) -> None:
    page, sent = visit(browser, site)
    open_chat(page)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    thread = saved(page)["thread"]
    page.locator("#restart").click()
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator("#launcherLabel")).to_have_text("Ask Aurora")
    assert saved(page) is None
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    assert saved(page)["thread"] != thread
    page.locator("#restart").click()
    page.reload()
    expect(page.locator("#launcherLabel")).to_have_text("Ask Aurora")
    open_chat(page)
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator("#log .msg")).to_have_count(0)


def test_the_tour_never_saves_and_gives_the_saved_chat_back_when_it_ends(browser: Any, site: str) -> None:
    page, _ = visit(browser, site, reduced_motion="reduce")
    page.locator(".hero__tour").click()
    expect(page.locator(".tour-panel")).to_be_visible()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".confirm")).to_be_visible()
    assert saved(page) is None
    page.keyboard.press("Escape")
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator("#launcherLabel")).to_have_text("Ask Aurora")
    assert saved(page) is None
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    before = saved(page)
    page.locator("#close").click()
    page.locator(".hero__tour").click()
    expect(page.locator(".tour-panel")).to_be_visible()
    expect(page.locator("#log .msg--user")).not_to_have_text([TRACK])
    page.keyboard.press("ArrowRight")
    assert saved(page) == before
    page.keyboard.press("Escape")
    expect(page.locator(".tour-panel")).to_have_count(0)
    expect(page.locator("#log .msg--user")).to_have_text([TRACK])
    expect(page.locator("#log .order-card")).to_be_visible()
    assert saved(page) == before
    expect(page.locator("#launcherLabel")).to_have_text("Continue chat")


BROKEN = [
    "not json at all",
    json.dumps({"v": 0, "thread": "abc", "session_state": None, "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}], "turns": [{"text": "hi", "data": {"response": "hello"}}]}),
    json.dumps({"v": 1, "thread": "abc", "session_state": None, "messages": [{"role": "user", "content": "hi"}], "turns": []}),
    json.dumps({"v": 1, "thread": "bad thread!", "session_state": None, "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}], "turns": [{"text": "hi", "data": {"response": "hello"}}]}),
    json.dumps({"v": 1, "thread": "abc", "session_state": None, "messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}], "turns": [{"text": "hi", "data": {"response": "hello", "trace": {"gate": "not a list"}, "pending": {"action": 5}}}]}),
]


@pytest.mark.parametrize("raw", BROKEN, ids=["not-json", "older-version", "no-turns", "bad-thread", "unreadable-reply"])
def test_broken_or_older_saved_data_is_ignored(browser: Any, site: str, raw: str) -> None:
    init = f"if (!sessionStorage.getItem('seeded')) {{ sessionStorage.setItem('seeded', '1'); sessionStorage.setItem({json.dumps(KEY)}, {json.dumps(raw)}); }}"
    page, sent = visit(browser, site, init=init)
    expect(page.locator("#launcherLabel")).to_have_text("Ask Aurora")
    assert saved(page) is None
    open_chat(page)
    expect(page.locator("#welcome")).to_be_visible()
    expect(page.locator("#log .msg")).to_have_count(0)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    assert [m["content"] for m in sent[-1]["messages"]] == [TRACK]
    assert page.errors == []


def test_a_restored_chat_handles_a_session_reset_like_a_live_one(browser: Any, site: str) -> None:
    def reply(body: dict[str, Any]) -> dict[str, Any]:
        said = [m["content"] for m in body["messages"] if m["role"] == "user"]
        if len(said) <= 2:
            return recorded(body["messages"])
        return {**TRACK_REPLY, "session_reset": True}

    page, _ = visit(browser, site, reply=reply)
    open_chat(page)
    starter(page, "Return an item")
    page.locator(".confirm").first.get_by_role("button", name="Yes, go ahead").click()
    expect(page.locator(".outcome--done")).to_be_visible()
    page.locator("#close").click()
    status = page.locator("#ordersBody tr", has_text="#1022").locator("td").nth(2)
    expect(status).to_have_text("Return requested in your demo copy")
    original = page.evaluate("(cell) => cell.dataset.original", status.element_handle())
    page.reload()
    expect(status).to_have_text("Return requested in your demo copy")
    expect(page.locator("#ordersBody tr.is-flash")).to_have_count(0)
    open_chat(page)
    page.fill("#input", TRACK)
    page.press("#input", "Enter")
    expect(page.locator("#log .bubble", has_text=RESET_NOTE)).to_have_count(1)
    expect(page.locator("#log .order-card").last).to_be_visible()
    page.locator("#close").click()
    expect(status).to_have_text(original)
    page.reload()
    open_chat(page)
    expect(page.locator("#log .bubble", has_text=RESET_NOTE)).to_have_count(1)
    expect(status).to_have_text(original)
    assert saved(page)["turns"][-1]["data"]["session_reset"] is True


def test_the_save_drops_the_oldest_turns_when_it_gets_too_big(browser: Any, site: str) -> None:
    padded = {**{k: v for k, v in TRACK_REPLY.items() if k != "session_state"}, "padding": "x" * 150000}
    turns = [{"text": f"{TRACK} ({i})", "data": padded} for i in range(3)]
    messages = [m for t in turns for m in ({"role": "user", "content": t["text"]}, {"role": "assistant", "content": TRACK_REPLY["response"]})]
    seed = json.dumps({"v": 1, "thread": "seededthread01", "session_state": None, "messages": messages, "turns": turns, "trimmed": False})
    init = f"if (!sessionStorage.getItem('seeded')) {{ sessionStorage.setItem('seeded', '1'); sessionStorage.setItem({json.dumps(KEY)}, {json.dumps(seed)}); }}"
    page, sent = visit(browser, site, reply=lambda body: TRACK_REPLY, init=init)
    open_chat(page)
    expect(page.locator("#log .msg--user")).to_have_count(3)
    expect(page.locator("#log .chat-note")).to_have_count(0)
    page.fill("#input", "And one more thing")
    page.press("#input", "Enter")
    expect(page.locator("#log .msg--user")).to_have_count(4)
    expect(page.locator("#log .msg__foot")).to_have_count(4)
    after = saved(page)
    assert [t["text"] for t in after["turns"]] == [f"{TRACK} (1)", f"{TRACK} (2)", "And one more thing"]
    assert after["trimmed"] is True and len(after["messages"]) == 8
    assert len(json.dumps(after)) <= 400000
    assert [x for x in sent if x["path"] == "stream"][-1]["thread_id"] == "seededthread01"
    page.reload()
    open_chat(page)
    expect(page.locator("#log .chat-note")).to_have_text("Earlier messages in this chat are not shown here.")
    expect(page.locator("#log .msg--user")).to_have_count(3)


def test_copy_puts_the_reply_text_on_the_clipboard_by_mouse_or_keyboard(browser: Any, site: str) -> None:
    page, _ = visit(browser, site, init=FAKE_CLIPBOARD)
    open_chat(page)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    copy = page.locator("#log .msg__copy")
    expect(copy).to_have_count(1)
    expect(copy).to_have_accessible_name("Copy reply")
    copy.click()
    expect(copy).to_have_text("Copied")
    expect(copy).to_have_attribute("data-state", "done")
    expect(page.locator("#chatNote")).to_have_text("Copied the reply.")
    text = page.evaluate("window.copied[0]")
    assert text.startswith("Your order #1001 has shipped") and "[" not in text
    expect(copy).to_have_attribute("data-state", "", timeout=4000)
    expect(copy).to_have_accessible_name("Copy reply")
    copy.focus()
    page.keyboard.press("Enter")
    expect(copy).to_have_text("Copied")
    page.keyboard.press("Space")
    page.wait_for_function("window.copied.length === 3")
    assert len(set(page.evaluate("window.copied"))) == 1


def test_copy_reaches_the_real_clipboard_in_chromium(browser: Any, site: str) -> None:
    if browser.browser_type.name != "chromium":
        pytest.skip("reading the clipboard back needs Chromium's clipboard permissions; the other browsers run the stubbed copy test")
    page, _ = visit(browser, site)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"], origin=site)
    open_chat(page)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    page.locator("#log .msg__copy").click()
    expect(page.locator("#log .msg__copy")).to_have_text("Copied")
    assert page.evaluate("navigator.clipboard.readText()").startswith("Your order #1001 has shipped")


def test_on_a_phone_a_restored_chat_opens_nothing_by_itself(browser: Any, site: str) -> None:
    page, sent = visit(browser, site, **PHONE)
    page.locator("#launcher").click()
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    page.reload()
    page.wait_for_timeout(600)
    expect(page.locator("#chat")).not_to_have_attribute("open", "")
    expect(page.locator("#chat")).not_to_have_class("is-inside")
    expect(page.locator("#launcherLabel")).to_have_text("Continue chat")
    open_chat(page)
    expect(page.locator("#chat")).not_to_have_class("is-inside")
    expect(page.locator("#stripText")).not_to_have_text("")
    expect(page.locator("#log .msg__copy")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_a_restored_chat_keeps_its_product_pictures_and_product_cards(browser: Any, site: str) -> None:
    def reply(body: dict[str, Any]) -> dict[str, Any]:
        if body["messages"][-1]["content"] == PRODUCT:
            return PRODUCT_REPLY
        return recorded(body["messages"])

    page, _ = visit(browser, site, reply=reply)
    open_chat(page)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    page.fill("#input", PRODUCT)
    page.press("#input", "Enter")
    expect(page.locator("#log .product-card")).to_have_count(2)
    pictures = page.locator("#log .order-card .thumb svg g > *").count()
    assert pictures > 0
    page.reload()
    open_chat(page)
    expect(page.locator("#log .product-card .product-card__name")).to_have_text(["Ember 750 Sleeping Bag", "Summit Ridge 2-Person Tent"])
    assert page.locator("#log .order-card .thumb svg g > *").count() == pictures
    page.locator("#log .product-card__add").first.click()
    expect(page.locator("#log .product-card__add").first).to_contain_text("Added")


def test_opening_the_chat_before_the_catalog_arrives_waits_for_the_restored_chat(browser: Any, site: str) -> None:
    page = browser.new_context(viewport=DESKTOP).new_page()
    page.route("**/health", lambda route: route.fulfill(json={"status": "ok", "release": "e2e"}))
    page.route("**/chat/stream", lambda route: route.fulfill(status=501, body=""))
    page.route("**/chat", lambda route: route.fulfill(json=recorded(route.request.post_data_json["messages"])))
    page.goto(site)
    open_chat(page)
    starter(page, "Track an order")
    expect(page.locator("#log .order-card")).to_be_visible()
    held: list[Any] = []
    page.route("**/data/products.json", lambda route: held.append(route))
    page.reload()
    expect(page.locator("#launcherLabel")).to_have_text("Continue chat")
    open_chat(page)
    page.wait_for_timeout(300)
    expect(page.locator("#welcome")).to_have_count(0)
    expect(page.locator("#log .msg--user")).to_have_text([TRACK], timeout=4000)
    expect(page.locator("#welcome")).to_have_count(0)
    for route in held:
        route.continue_()
