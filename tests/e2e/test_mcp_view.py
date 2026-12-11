import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from mcp_server import server
from mcp_server.backends.sim import SimStoreBackend
from mcp_server.simdb import load_db

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

VIEW = Path("mcp_server/order_card.html").read_text()
DB = load_db("data/sim/seed.json")

HOST = """<!doctype html>
<html><head><meta charset="utf-8"><title>Fake host</title></head>
<body style="margin:0">
<iframe id="view" title="Order card" sandbox="allow-scripts" style="display:block;width:560px;height:80px;border:0"></iframe>
<script>
  const frame = document.getElementById("view");
  window.got = [];
  window.context = {};
  window.capabilities = {};
  window.addEventListener("message", (event) => {
    if (event.source !== frame.contentWindow) return;
    const message = event.data;
    window.got.push(message);
    if (message.method === "ui/initialize") {
      frame.contentWindow.postMessage({ jsonrpc: "2.0", id: message.id, result: {
        protocolVersion: "2026-01-26", hostInfo: { name: "fake-host", version: "1.0.0" },
        hostCapabilities: window.capabilities, hostContext: window.context } }, "*");
    }
    if (message.method === "ui/notifications/size-changed") frame.style.height = `${message.params.height}px`;
    if (message.method === "ui/open-link") frame.contentWindow.postMessage({ jsonrpc: "2.0", id: message.id, result: {} }, "*");
  });
  window.send = (message) => frame.contentWindow.postMessage({ jsonrpc: "2.0", ...message }, "*");
  window.start = (html, context, capabilities) => {
    window.context = context;
    window.capabilities = capabilities;
    frame.srcdoc = html;
  };
</script>
</body></html>"""


def tool_results() -> dict[str, Any]:
    order = DB.orders["#1001"]
    calls = {
        "found": {"order_number": order.name, "email": order.email},
        "missing": {"order_number": "#1001", "email": "nobody@example.com"},
        "bad": {"order_number": "abc", "email": "x"},
    }
    out: dict[str, Any] = {}

    async def run() -> None:
        async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
            for key, args in calls.items():
                result = await session.call_tool("get_order_status", args)
                out[key] = result.model_dump(mode="json", by_alias=True, exclude_none=True)

    saved = server._backend
    server._backend = SimStoreBackend(load_db("data/sim/seed.json"))
    try:
        worker = threading.Thread(target=anyio.run, args=(run,))
        worker.start()
        worker.join(30)
    finally:
        server._backend = saved
    return out


@pytest.fixture(scope="module")
def results() -> dict[str, Any]:
    return tool_results()


@pytest.fixture(autouse=True)
def close_pages(browser: Any) -> Iterator[None]:
    yield
    for context in browser.contexts:
        context.close()


def host(browser: Any, context: dict[str, Any] | None = None, capabilities: dict[str, Any] | None = None) -> tuple[Any, list[str]]:
    page = browser.new_context().new_page()
    requests: list[str] = []
    page.on("request", lambda r: requests.append(r.url))
    page.route("**/*", lambda route: route.abort())
    page.set_content(HOST)
    page.evaluate("([html, context, capabilities]) => start(html, context, capabilities)", [VIEW, context or {"theme": "light"}, capabilities or {}])
    page.wait_for_function("got.some((m) => m.method === 'ui/notifications/initialized')")
    return page, requests


def sent(page: Any, method: str) -> list[dict[str, Any]]:
    return page.evaluate("(method) => got.filter((m) => m.method === method)", method)


def test_the_view_shakes_hands_then_draws_the_order_and_reports_its_size(browser: Any, results: dict[str, Any]) -> None:
    page, requests = host(browser)
    order = [m.get("method") for m in page.evaluate("got")]
    assert order[:2] == ["ui/initialize", "ui/notifications/initialized"]
    (init,) = sent(page, "ui/initialize")
    assert init["params"]["protocolVersion"] == "2026-01-26"
    assert init["params"]["appInfo"]["name"] == "aurora-order-card" and init["params"]["appCapabilities"] == {}
    view = page.frame_locator("#view")
    page.evaluate("send({ method: 'ui/notifications/tool-input', params: { arguments: { order_number: '#1001', email: 'x@example.com' } } })")
    expect(view.locator(".notice__title")).to_have_text("Looking up order #1001")
    expect(view.locator("body")).not_to_contain_text("x@example.com")
    page.evaluate("(result) => send({ method: 'ui/notifications/tool-result', params: result })", results["found"])
    structured = results["found"]["structuredContent"]
    expect(view.locator("h1")).to_have_text("Order #1001")
    expect(view.locator(".pill")).to_have_text("Shipped")
    expect(view.locator(".step.is-done .step__name")).to_have_text(["Placed", "Shipped"])
    expect(view.locator('.step[aria-current="step"] .step__name')).to_have_text("Shipped")
    expect(view.locator(".item__name")).to_have_text([i["title"] for i in structured["items"]])
    expect(view.locator(".total strong")).to_have_text(structured["total"])
    track = structured["tracking"][0]
    expect(view.locator("a.track")).to_have_attribute("href", track["url"])
    expect(view.locator(".carrier")).to_have_text(f"{track['carrier']} tracking {track['number']}")
    page.wait_for_function("(() => { const s = got.filter((m) => m.method === 'ui/notifications/size-changed'); return s.length && s[s.length - 1].params.height > 300; })()")
    last = sent(page, "ui/notifications/size-changed")[-1]["params"]
    card = view.locator(".card").bounding_box()
    assert abs(last["height"] - (card["height"] + 6)) <= 2 and last["width"] == 560
    expect(page.locator("#view")).to_have_css("height", f"{last['height']}px")
    assert page.frame_locator("#view").locator("html").evaluate("(html) => html.scrollHeight <= innerHeight")
    expect(view.locator("button")).to_have_count(0)
    expect(view.locator("a")).to_have_count(1)
    assert requests == []


def test_the_view_follows_the_host_theme_and_its_colors(browser: Any, results: dict[str, Any]) -> None:
    page, _ = host(browser, {"theme": "dark"})
    page.evaluate("(result) => send({ method: 'ui/notifications/tool-result', params: result })", results["found"])
    view = page.frame_locator("#view")
    html = view.locator("html")
    expect(html).to_have_attribute("data-theme", "dark")
    assert html.evaluate("(n) => getComputedStyle(n).colorScheme") == "dark"
    expect(view.locator(".card")).to_have_css("background-color", "rgb(21, 39, 58)")
    page.evaluate("send({ method: 'ui/notifications/host-context-changed', params: { theme: 'light' } })")
    expect(html).to_have_attribute("data-theme", "light")
    expect(view.locator(".card")).to_have_css("background-color", "rgb(255, 255, 255)")
    styles = {"variables": {"--color-background-primary": "rgb(250, 249, 245)", "--color-text-primary": "rgb(20, 20, 19)"}}
    page.evaluate("(styles) => send({ method: 'ui/notifications/host-context-changed', params: { styles } })", styles)
    expect(view.locator(".card")).to_have_css("background-color", "rgb(250, 249, 245)")
    expect(view.locator("h1")).to_have_css("color", "rgb(20, 20, 19)")
    expect(html).to_have_attribute("data-theme", "light")


def test_a_missing_order_and_a_bad_lookup_read_plainly(browser: Any, results: dict[str, Any]) -> None:
    page, requests = host(browser)
    view = page.frame_locator("#view")
    page.evaluate("(result) => send({ method: 'ui/notifications/tool-result', params: result })", results["missing"])
    expect(view.locator(".notice__title")).to_have_text("No order found")
    expect(view.locator(".notice__text")).to_have_text("No order found matching that order number and email address.")
    page.evaluate("(result) => send({ method: 'ui/notifications/tool-result', params: result })", results["bad"])
    expect(view.locator(".notice__title")).to_have_text("The lookup did not work")
    expect(view.locator(".notice__text")).to_have_text("order_number must contain the order's digits, for example #1001")
    page.evaluate("send({ method: 'ui/notifications/tool-cancelled', params: {} })")
    expect(view.locator(".notice__title")).to_have_text("The lookup was cancelled")
    assert requests == []


def test_the_view_answers_ping_and_teardown(browser: Any) -> None:
    page, _ = host(browser)
    page.evaluate("send({ id: 41, method: 'ping', params: {} }); send({ id: 42, method: 'ui/resource-teardown', params: {} }); send({ id: 43, method: 'tools/call', params: {} })")
    page.wait_for_function("got.filter((m) => m.id >= 41 && !m.method).length === 3")
    replies = {m["id"]: m for m in page.evaluate("got.filter((m) => m.id >= 41 && !m.method)")}
    assert replies[41]["result"] == {} and replies[42]["result"] == {}
    assert replies[43]["error"]["code"] == -32601


def test_order_data_is_drawn_as_text_never_as_markup(browser: Any, results: dict[str, Any]) -> None:
    page, requests = host(browser)
    result = json.loads(json.dumps(results["found"]))
    trap = '<img src="https://example.com/x.png" onerror="parent.postMessage(\'hit\', \'*\')">'
    result["structuredContent"]["items"][0]["title"] = trap
    result["structuredContent"]["tracking"][0]["url"] = "javascript:parent.postMessage('hit', '*')"
    page.evaluate("(result) => send({ method: 'ui/notifications/tool-result', params: result })", result)
    view = page.frame_locator("#view")
    expect(view.locator(".item__name").first).to_have_text(trap)
    expect(view.locator("img")).to_have_count(0)
    expect(view.locator("a")).to_have_count(0)
    page.wait_for_timeout(300)
    assert "hit" not in page.evaluate("got") and requests == []


def test_the_track_link_asks_the_host_to_open_it(browser: Any, results: dict[str, Any]) -> None:
    page, requests = host(browser, capabilities={"openLinks": {}})
    page.evaluate("(result) => send({ method: 'ui/notifications/tool-result', params: result })", results["found"])
    page.frame_locator("#view").locator("a.track").click()
    page.wait_for_function("got.some((m) => m.method === 'ui/open-link')")
    (asked,) = sent(page, "ui/open-link")
    assert asked["params"] == {"url": results["found"]["structuredContent"]["tracking"][0]["url"]}
    assert len(page.context.pages) == 1 and requests == []
