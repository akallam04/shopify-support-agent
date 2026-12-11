from typing import Any

import pytest
from site_server import release

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

DESKTOPS = [(1024, 600), (1024, 768), (1280, 720), (1366, 768), (1440, 900), (1536, 864), (1920, 1080)]
MEASURE = """(figure) => {
  const svg = document.querySelector(`${figure} .trail__svg`);
  if (!svg || !svg.getBoundingClientRect().width) return null;
  const px = (el) => { const m = el.getScreenCTM(); return parseFloat(getComputedStyle(el).fontSize) * Math.hypot(m.a, m.b); };
  const signs = [...svg.querySelectorAll('.trail__sign')].map((r) => r.getBoundingClientRect());
  const touch = (a, b, gap) => a.left < b.right + gap && b.left < a.right + gap && a.top < b.bottom + gap && b.top < a.bottom + gap;
  const clashes = [];
  signs.forEach((a, i) => signs.slice(i + 1).forEach((b) => { if (touch(a, b, 2)) clashes.push('plates'); }));
  for (const plate of svg.querySelectorAll('.trail__plate')) {
    const sign = plate.querySelector('.trail__sign').getBoundingClientRect();
    const label = plate.querySelector('.trail__label').getBoundingClientRect();
    if (label.left < sign.left || label.right > sign.right) clashes.push(`${plate.dataset.node} label leaves its sign`);
    const time = plate.querySelector('.trail__time');
    if (!time.textContent) continue;
    const box = time.getBoundingClientRect();
    signs.forEach((s) => { if (s !== sign && touch(box, s, 0)) clashes.push(`${plate.dataset.node} time touches a sign`); });
  }
  return {
    label: Math.min(...[...svg.querySelectorAll('.trail__label')].map(px)),
    time: Math.min(...[...svg.querySelectorAll('.trail__time')].map(px)),
    timed: svg.querySelectorAll('.trail__time:not(:empty)').length,
    clashes,
  };
}"""
AT_REPLY = """(figure) => {
  const svg = document.querySelector(`${figure} .trail__svg`);
  const hiker = svg && svg.querySelector('.trail__hiker');
  const reply = svg && svg.querySelector('.trail__plate[data-node="reply"]');
  return Boolean(hiker && reply) && hiker.classList.contains('is-resting') && hiker.getAttribute('transform') === reply.getAttribute('transform');
}"""


def readable(page: Any, figure: str, where: str, settled: str | None = None) -> dict[str, Any]:
    if settled:
        page.wait_for_function(settled, arg=figure, polling=100, timeout=5000)
    else:
        page.wait_for_function("(f) => { const s = document.querySelector(`${f} .trail__svg`); return s && s.getBoundingClientRect().width > 0; }", arg=figure)
        page.wait_for_timeout(600)
    found = page.evaluate(MEASURE, figure)
    assert found["label"] >= 11, f"{where}: labels at {found['label']:.1f}px"
    assert found["time"] >= 10, f"{where}: times at {found['time']:.1f}px"
    assert found["clashes"] == [], f"{where}: {found['clashes']}"
    return found


@pytest.mark.parametrize("size", DESKTOPS, ids=[f"{w}x{h}" for w, h in DESKTOPS])
def test_map_text_stays_readable_at_every_desktop_size(browser: Any, site: str, size: tuple[int, int]) -> None:
    width, height = size
    key = f"map-{width}x{height}-{browser.browser_type.name}"
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_cookies([{"name": "stream", "value": f"hold=STEP_FINISHED%3Aorder_tools&key={key}", "url": site}])
    page = context.new_page()
    page.route("**/health", lambda route: route.fulfill(json={"status": "ok", "release": "e2e"}))
    page.goto(site)
    readable(page, "#trail", f"home map at {width}x{height}")
    page.locator("#launcher").click()
    readable(page, "#agentTrail", f"panel map at {width}x{height}")
    page.locator(".starter", has_text="Track an order").click()
    expect(page.locator("#chat")).to_have_attribute("data-inside", "live")
    readable(page, "#agentTrail", f"live panel map at {width}x{height}")
    release(key)
    expect(page.locator("#chat")).to_have_attribute("data-inside", "shown")
    after = readable(page, "#agentTrail", f"panel map after a reply at {width}x{height}", settled=AT_REPLY)
    assert after["timed"] >= 2
    page.goto(f"{site}/how-it-works.html")
    readable(page, "[data-trail-map]", f"How it works map at {width}x{height}")
