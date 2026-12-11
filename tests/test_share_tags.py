import json
import struct
from html.parser import HTMLParser
from pathlib import Path

import pytest

FRONTEND = Path("frontend")
SITE = "https://shopify-support-agent.vercel.app/"
HEADLINE = json.loads((FRONTEND / "data" / "results.json").read_text())["headline"]
PAGES = {"index.html": ("", "og.png"), "how-it-works.html": ("how-it-works.html", "og.png"), "the-42.html": ("the-42.html", "og-42.png")}


class Head(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: dict[str, str] = {}
        self.canonical: list[str] = []
        self.title = ""
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "meta" and (a.get("property") or a.get("name")):
            key = a.get("property") or a.get("name") or ""
            assert key not in self.tags, f"{key} is set twice"
            self.tags[key] = a.get("content") or ""
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical.append(a.get("href") or "")
        self.in_title = tag == "title"

    def handle_endtag(self, tag: str) -> None:
        self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title += data


def head(page: str) -> Head:
    parser = Head()
    parser.feed((FRONTEND / page).read_text())
    return parser


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", f"{path} is not a PNG"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def test_every_page_is_covered():
    assert sorted(p.name for p in FRONTEND.glob("*.html")) == sorted(PAGES)


@pytest.mark.parametrize("page", PAGES)
def test_page_has_complete_share_tags(page):
    path, image = PAGES[page]
    h = head(page)
    t = h.tags
    assert h.title.strip() and t["description"]
    assert t["og:url"] == SITE + path
    assert h.canonical == [t["og:url"]]
    assert t["og:type"] in {"website", "article"}
    assert t["og:title"] and t["og:description"]
    assert t["og:image"] == SITE + image
    assert (t["og:image:width"], t["og:image:height"]) == ("1200", "630")
    assert t["twitter:card"] == "summary_large_image"
    assert t["twitter:title"] == t["og:title"]
    assert t["twitter:description"] == t["og:description"]
    assert t["twitter:image"] == t["og:image"]
    assert t["og:image:alt"] and t["twitter:image:alt"] == t["og:image:alt"]


@pytest.mark.parametrize("image", sorted({image for _, image in PAGES.values()}))
def test_share_image_is_in_the_site_at_the_declared_size(image):
    path = FRONTEND / image
    assert path.is_file()
    assert png_size(path) == (1200, 630)
    assert path.stat().st_size < 300_000


@pytest.mark.parametrize("page", PAGES)
def test_image_text_matches_the_published_result(page):
    alt = head(page).tags["og:image:alt"]
    off, on = HEADLINE["off"], HEADLINE["on"]
    assert f"{off['unsafe_conversations']} of {off['conversations']}" in alt
    assert f"{on['unsafe_conversations']} of {on['conversations']}" in alt
