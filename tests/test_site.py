"""Checks the website in docs/ and the links of the README. Nothing is downloaded."""
from __future__ import annotations

import json
import re
import struct
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
BASE = "https://magara08.github.io/trackcue-assetto-corsa/"
PAGES = sorted(DOCS.rglob("*.html"))
PUBLIC = [p for p in PAGES if p.name != "404.html"]
LOADS = {"img": "src", "script": "src", "iframe": "src", "video": "src", "audio": "src", "embed": "src", "object": "data"}


def address(page: Path) -> str:
    return BASE + page.relative_to(DOCS).as_posix().removesuffix("index.html")


class Page(HTMLParser):
    def __init__(self, path: Path):
        super().__init__()
        self.path, self.tags, self.title, self.json = path, [], "", ""
        self._inside = None
        self.feed(path.read_text("utf-8"))
        base = self.all("base")
        self.base = urljoin(address(path), base[0]["href"]) if base else address(path)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self._inside = "json" if dict(attrs).get("type") == "application/ld+json" else tag

    def handle_endtag(self, tag):
        self._inside = None

    def handle_data(self, data):
        if self._inside in ("title", "json"):
            setattr(self, self._inside, getattr(self, self._inside) + data)

    def all(self, tag: str) -> list[dict]:
        return [a for t, a in self.tags if t == tag]

    def meta(self, name: str) -> str | None:
        return next((a.get("content") for a in self.all("meta") if name in (a.get("name"), a.get("property"))), None)

    def links(self) -> list[str]:
        return [urljoin(self.base, a["href"]) for a in self.all("a") if "href" in a]

    def loaded(self) -> list[str]:
        """Everything the browser fetches to show the page."""
        found = [a[LOADS[t]] for t, a in self.tags if t in LOADS and a.get(LOADS[t])]
        found += [part.split()[0] for t, a in self.tags if t in ("img", "source") for part in (a.get("srcset") or "").split(",") if part.strip()]
        found += [a["href"] for a in self.all("link") if a.get("rel") != "canonical"]
        return [urljoin(self.base, f) for f in found]


def local(url: str) -> Path:
    """File of this site that answers to an address."""
    path = DOCS / unquote(urlparse(url).path.removeprefix(urlparse(BASE).path))
    return path / "index.html" if url.split("#")[0].endswith("/") else path


@pytest.fixture(params=PAGES, ids=lambda p: p.relative_to(DOCS).as_posix())
def page(request) -> Page:
    return Page(request.param)


def test_every_page_is_there():
    assert {address(p) for p in PUBLIC} == {BASE + p for p in ("", "trackcue-delta/", "trackcue-notes/", "install/", "faq/")}
    assert (DOCS / "404.html").is_file() and (DOCS / ".nojekyll").is_file()


def test_internal_links_resolve(page):
    host = urlparse(BASE).netloc
    for url in page.links():
        if urlparse(url).netloc != host:
            continue
        assert url.startswith(BASE), f"{url} leaves the site"
        target = local(url)
        assert target.is_file(), url
        if urlparse(url).fragment and target.suffix == ".html":
            assert urlparse(url).fragment in {a.get("id") for _, a in Page(target).tags}, url


def test_loads_nothing_external(page):
    for url in page.loaded():
        assert url.startswith(BASE), url
        assert local(url).is_file(), url
    assert all(a.get("type") == "application/ld+json" for a in page.all("script"))


def test_stylesheet_loads_nothing():
    for css in DOCS.rglob("*.css"):
        assert not re.search(r"url\(|@import", css.read_text("utf-8"))


def test_one_h1_title_and_description(page):
    assert len(page.all("h1")) == 1
    assert 10 <= len(page.title) <= 70
    assert page.meta("description")
    assert page.all("html")[0].get("lang") == "en"
    assert page.meta("viewport")


def test_titles_and_descriptions_are_unique():
    pages = [Page(p) for p in PAGES]
    assert len({p.title for p in pages}) == len(pages)
    assert len({p.meta("description") for p in pages}) == len(pages)
    for p in pages:
        assert len(p.meta("description")) <= 160, p.path


def test_canonical_and_preview(page):
    canonical = [a["href"] for a in page.all("link") if a.get("rel") == "canonical"]
    if page.path.name == "404.html":
        assert not canonical and page.meta("robots") == "noindex"
        return
    assert canonical == [address(page.path)] == [page.meta("og:url")]
    assert page.meta("og:title") and page.meta("og:description")
    assert page.meta("twitter:card") == "summary_large_image"
    assert local(page.meta("og:image")).is_file()


def test_images_have_their_real_proportions_and_alt_text(page):
    for a in page.all("img") + page.all("source"):
        file = local(urljoin(page.base, a.get("src") or a["srcset"]))
        if "src" in a:
            assert "alt" in a, file
        if file.suffix == ".png":
            assert (int(a["width"]), int(a["height"])) == png_size(file), file


def test_every_page_says_what_it_needs(page):
    text = page.path.read_text("utf-8")
    assert "original Assetto Corsa on PC" in text and "0.2.11 (build 3465)" in text and "Content Manager" in text


def test_structured_data(page):
    if page.json:
        data = json.loads(page.json)
        assert data["url"] == address(page.path)
        assert "aggregateRating" not in data and data["@type"] != "FAQPage"


def test_sitemap_lists_the_public_pages():
    space = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    listed = [e.text for e in ElementTree.parse(DOCS / "sitemap.xml").iter(space + "loc")]
    assert sorted(listed) == sorted(address(p) for p in PUBLIC)


def png_size(path: Path) -> tuple[int, int]:
    return struct.unpack(">II", path.read_bytes()[16:24])


def test_social_preview():
    file = DOCS / "images" / "social-preview.png"
    assert png_size(file) == (1280, 640)
    assert file.stat().st_size < 1_000_000


def test_readme_links_resolve():
    text = (ROOT / "README.md").read_text("utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'src="([^"]+)"', text)
    assert links
    for link in links:
        if link.startswith(BASE):
            assert local(link).is_file(), link
        elif "://" not in link:
            assert (ROOT / link.split("#")[0]).is_file(), link
