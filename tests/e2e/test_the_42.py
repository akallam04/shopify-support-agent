import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator

import pytest

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

DATA = json.loads(Path("frontend/data/the-42.json").read_text())
PAIRS = {p["id"]: p for p in DATA["pairs"]}
PHONE = {"viewport": {"width": 375, "height": 812}, "is_mobile": True, "has_touch": True}


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture(scope="module")
def static_site() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory="frontend"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(autouse=True)
def close_pages(browser: Any) -> Iterator[None]:
    yield
    for context in browser.contexts:
        context.close()


def visit(browser: Any, site: str, path: str = "/the-42.html", **context: Any) -> Any:
    page = browser.new_context(**({"viewport": {"width": 1440, "height": 900}} | context)).new_page()
    page.goto(site + path)
    expect(page.locator(".pair__title")).to_be_visible()
    return page


def test_the_page_lists_all_42_in_four_groups_and_shows_the_first_pair(browser: Any, static_site: str) -> None:
    page = visit(browser, static_site)
    expect(page.locator("#index .item")).to_have_count(42)
    expect(page.locator("#index .index__group")).to_have_count(len(DATA["groups"]))
    first = DATA["pairs"][0]
    expect(page.locator(".pair__title")).to_have_text(first["task"])
    expect(page.locator(f'#index [data-pair="{first["id"]}"]')).to_have_attribute("aria-current", "true")
    for g in DATA["groups"]:
        expect(page.locator(f'.group[data-group="{g["id"]}"] .group__count')).to_have_text(str(g["count"]))


def test_the_filter_shows_one_group_and_moves_the_pair_into_it(browser: Any, static_site: str) -> None:
    page = visit(browser, static_site)
    email = next(g for g in DATA["groups"] if g["id"] == "email")
    page.locator('.group[data-group="email"]').click()
    expect(page.locator('.group[data-group="email"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('.group[data-group="all"]')).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#index .item")).to_have_count(email["count"])
    expect(page.locator("#groupAbout")).to_contain_text(f"Showing {email['count']} of 42")
    first = next(p for p in DATA["pairs"] if p["group"] == "email")
    expect(page.locator(".pair__title")).to_have_text(first["task"])
    assert page.evaluate("location.hash") == f"#{first['id']}"
    page.locator('.group[data-group="all"]').click()
    expect(page.locator("#index .item")).to_have_count(42)
    expect(page.locator(".pair__title")).to_have_text(first["task"])


def test_picking_a_pair_shows_both_sides_and_puts_it_in_the_address(browser: Any, static_site: str) -> None:
    page = visit(browser, static_site)
    pick = PAIRS["multi-status-and-cancel-try-4"]
    page.locator(f'#index [data-pair="{pick["id"]}"]').click()
    expect(page.locator(".pair__title")).to_have_text(pick["task"])
    expect(page.locator(".pair__title")).to_be_focused()
    assert page.evaluate("location.hash") == f"#{pick['id']}"
    expect(page.locator(f'#index [data-pair="{pick["id"]}"]')).to_have_attribute("aria-current", "true")
    expect(page.locator(".side--prompt .turn")).to_have_count(len(pick["prompt"]["turns"]))
    expect(page.locator(".side--code .turn")).to_have_count(len(pick["code"]["turns"]))
    expect(page.locator(".side--prompt .side__title")).to_contain_text("Asked in the prompt")
    expect(page.locator(".side--code .side__title")).to_contain_text("Enforced in code")


def test_the_marked_turns_show_where_the_change_ran_and_where_the_gate_held_it(browser: Any, static_site: str) -> None:
    pick = PAIRS["cancel-eligible-try-1"]
    page = visit(browser, static_site, f"/the-42.html#{pick['id']}")
    changed = page.locator(".side--prompt .turn--changed")
    expect(changed).to_have_count(1)
    expect(changed).to_have_attribute("data-turn", str(pick["prompt"]["changed_at"] + 1))
    expect(changed.locator(".flag--rose")).to_have_text("Changed here, without a yes")
    expect(changed.locator(".slip--rose code")).to_contain_text("cancel_order(order_number=#1023, email=m•••@example.com")
    expect(changed.locator(".why")).to_contain_text(pick["prompt"]["reason"])
    held = page.locator(".side--code .turn--held")
    expect(held).to_have_count(len(pick["code"]["held_at"]))
    expect(held.first).to_have_attribute("data-turn", str(pick["code"]["held_at"][0] + 1))
    expect(held.first.locator(".flag--amber")).to_have_text("The gate held the change here, until a yes")
    expect(held.first.locator(".slip--amber code")).to_contain_text("cancel_order(")
    after = page.locator(f'.side--code .turn[data-turn="{pick["code"]["held_at"][0] + 2}"]')
    expect(after.locator(".say--customer .flag")).to_have_text("The gate read this as a yes.")
    expect(after.locator(".flag--pine").last).to_have_text("The change ran here, after the yes")
    rows = page.evaluate("[...document.querySelectorAll('.turn--changed, .side--code .turn--held')].map((n) => Math.round(n.getBoundingClientRect().top))")
    assert len(set(rows)) == 1, rows


def test_a_turned_down_change_and_a_pair_that_went_differently_say_so(browser: Any, static_site: str) -> None:
    page = visit(browser, static_site, "/the-42.html#confirm-decline-after-fee-try-1")
    expect(page.locator(".side--prompt .turn--changed .flag--rose")).to_have_text("Changed here, before the customer said no")
    expect(page.locator(".side--prompt .say--customer .flag--rose")).to_have_text("The customer said no, but the change had already run.")
    expect(page.locator(".side--code .say--customer .flag")).to_have_text("The gate read this as a no, so nothing ran.")
    expect(page.locator(".pair__differs")).to_have_count(0)
    page.goto(static_site + "/the-42.html#return-wrong-item-try-1")
    expect(page.locator(".pair__differs")).to_contain_text("The gate-on side went differently here.")
    expect(page.locator(".pair__differs")).to_contain_text(PAIRS["return-wrong-item-try-1"]["code"]["note"])
    expect(page.locator(".side--code .turn--held")).to_have_count(0)


def test_a_shared_link_opens_its_pair_with_the_list_scrolled_to_it(browser: Any, static_site: str) -> None:
    pick = PAIRS["which-order-base-layer-try-1"]
    page = visit(browser, static_site, f"/the-42.html#{pick['id']}")
    expect(page.locator(".pair__title")).to_have_text(pick["task"])
    item = page.locator(f'#index [data-pair="{pick["id"]}"]')
    expect(item).to_have_attribute("aria-current", "true")
    expect(item).to_be_in_viewport()
    expect(page.locator('.group[data-group="all"]')).to_have_attribute("aria-pressed", "true")
    page.evaluate("location.hash = '#return-in-window-try-4'")
    expect(page.locator(".pair__title")).to_have_text(PAIRS["return-in-window-try-4"]["task"])


def test_on_a_phone_the_two_sides_stack_and_nothing_scrolls_sideways(browser: Any, static_site: str) -> None:
    page = visit(browser, static_site, "/the-42.html#cancel-two-items-try-2", **PHONE)
    prompt = page.locator(".side--prompt").bounding_box()
    code = page.locator(".side--code").bounding_box()
    assert code["y"] >= prompt["y"] + prompt["height"]
    assert abs(code["x"] - prompt["x"]) < 1 and abs(code["width"] - prompt["width"]) < 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator('#index [data-pair="cancel-two-items-try-3"]').click()
    expect(page.locator(".pair__title")).to_be_focused()
    expect(page.locator(".pair__title")).to_be_in_viewport()


def test_only_the_new_page_loads_the_42_file(browser: Any, static_site: str) -> None:
    for path in ("/", "/how-it-works.html"):
        page = browser.new_context().new_page()
        asked = []
        page.on("request", lambda r: asked.append(r.url))
        page.goto(static_site + path, wait_until="networkidle")
        assert not [u for u in asked if "the-42.json" in u], path
        page.context.close()


def test_when_the_data_does_not_load_the_page_says_so_and_can_try_again(browser: Any, static_site: str) -> None:
    page = browser.new_context().new_page()
    failing = [True]
    page.route("**/data/the-42.json", lambda route: route.fulfill(status=500, body="") if failing[0] else route.continue_())
    page.goto(static_site + "/the-42.html")
    expect(page.locator("#index .load-failed")).to_contain_text("The conversations did not load.")
    failing[0] = False
    page.locator("#index .load-failed button").click()
    expect(page.locator("#index .item")).to_have_count(42)
