import json
import re
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.memory import create_connected_server_and_client_session

from app.config import Settings
from mcp_server import server
from mcp_server.backends.sim import SimStoreBackend
from mcp_server.simdb import load_db

URI = "ui://aurora/order-card"
MIME = "text/html;profile=mcp-app"
VIEW = Path("mcp_server/order_card.html").read_text()
DB = load_db("data/sim/seed.json")
ORDER = DB.orders["#1001"]


@pytest.fixture(autouse=True)
def sim_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_backend", SimStoreBackend(load_db("data/sim/seed.json")))


def in_memory(steps: Any) -> Any:
    async def run() -> Any:
        async with create_connected_server_and_client_session(server.mcp._mcp_server) as session:
            return await steps(session)

    return anyio.run(run)


def test_the_order_tool_points_at_the_order_card() -> None:
    listed = in_memory(lambda s: s.list_tools())
    tools = {t.name: t for t in listed.tools}
    assert tools["get_order_status"].meta == {"ui": {"resourceUri": URI}, "ui/resourceUri": URI}
    assert tools["check_inventory"].meta is None


def test_the_order_card_is_an_mcp_app_resource_with_the_view_in_it() -> None:
    listed = in_memory(lambda s: s.list_resources())
    card = next(r for r in listed.resources if str(r.uri) == URI)
    assert card.mimeType == MIME and card.name == "order_card"
    read = in_memory(lambda s: s.read_resource(URI))
    (content,) = read.contents
    assert content.mimeType == MIME
    assert content.text == VIEW
    assert content.meta == {"ui": {"prefersBorder": False}}


def test_the_view_loads_nothing_from_outside() -> None:
    assert re.findall(r"https?://[^\s\"'<>)]+", VIEW) == ["http://www.w3.org/2000/svg"]
    for pattern in (r"<script[^>]+src", r"<link\b", r"<img\b", r"<iframe\b", r"<object\b", r"<embed\b"):
        assert not re.search(pattern, VIEW, re.I), pattern
    (style,) = re.findall(r"<style>(.*?)</style>", VIEW, re.S)
    for pattern in (r"@import", r"url\(", r"@font-face"):
        assert not re.search(pattern, style, re.I), pattern
    for call in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "import(", "eval(", "new Function"):
        assert call not in VIEW, call
    assert "<button" not in VIEW


def test_the_order_tool_returns_structured_content_matching_its_text() -> None:
    args = {"order_number": ORDER.name, "email": ORDER.email}
    found = in_memory(lambda s: s.call_tool("get_order_status", args))
    assert not found.isError
    assert found.structuredContent == json.loads(found.content[0].text)
    assert found.structuredContent["found"] is True and found.structuredContent["order_number"] == "#1001"
    assert {"items", "tracking", "total", "placed"} <= found.structuredContent.keys()
    missing = in_memory(lambda s: s.call_tool("get_order_status", {"order_number": "#1001", "email": "nobody@example.com"}))
    assert missing.structuredContent == {"found": False, "message": "No order found matching that order number and email address."}
    bad = in_memory(lambda s: s.call_tool("get_order_status", {"order_number": "abc", "email": "x"}))
    assert bad.isError and bad.structuredContent is None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def http_server() -> Iterator[str]:
    port = free_port()
    running = uvicorn.Server(uvicorn.Config(server.http_app(), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not running.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert running.started
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    thread.join(5)


def test_http_mode_serves_the_tools_and_the_view(http_server: str) -> None:
    async def run() -> tuple[Any, Any, Any]:
        async with streamable_http_client(f"{http_server}/mcp") as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                view = await session.read_resource(URI)
                result = await session.call_tool("get_order_status", {"order_number": ORDER.name, "email": ORDER.email})
                return listed, view, result

    listed, view, result = anyio.run(run)
    tools = {t.name: t for t in listed.tools}
    assert set(tools) == {"get_order_status", "check_inventory"}
    assert tools["get_order_status"].meta["ui"]["resourceUri"] == URI
    assert view.contents[0].mimeType == MIME and view.contents[0].text == VIEW
    assert result.structuredContent["order_number"] == "#1001"


def test_http_mode_answers_pages_on_this_computer_only(http_server: str) -> None:
    preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    local = httpx.options(f"{http_server}/mcp", headers={"Origin": "http://localhost:8080", **preflight})
    assert local.status_code == 200
    assert local.headers["access-control-allow-origin"] == "http://localhost:8080"
    other = httpx.options(f"{http_server}/mcp", headers={"Origin": "https://example.com", **preflight})
    assert "access-control-allow-origin" not in other.headers
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    accept = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    assert httpx.post(f"{http_server}/mcp", json=body, headers={**accept, "Origin": "https://example.com"}).status_code == 403
    assert httpx.post(f"{http_server}/mcp", json=body, headers={**accept, "Host": "example.com"}).status_code == 421


def test_main_serves_stdio_by_default_and_http_on_this_computer_with_the_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, Any]] = []
    monkeypatch.setattr(server, "get_settings", lambda: Settings(_env_file=None, store_backend="sim"))
    monkeypatch.setattr(server.mcp, "run", lambda *a, **k: calls.append(("stdio", None)))
    monkeypatch.setattr(server, "http_app", lambda: "app")
    monkeypatch.setattr(uvicorn, "run", lambda app, **k: calls.append(("http", (app, k["host"], k["port"]))))
    monkeypatch.setattr("sys.argv", ["server"])
    server.main()
    monkeypatch.setattr("sys.argv", ["server", "--http", "--port", "3999"])
    server.main()
    assert calls == [("stdio", None), ("http", ("app", "127.0.0.1", 3999))]
