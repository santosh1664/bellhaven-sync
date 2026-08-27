from __future__ import annotations

import html
import re
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from .models import WebsiteLocation
from .normalize import collapse


class IncompleteScrapeError(RuntimeError):
    pass


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            if href:
                self.links.append(html.unescape(href))


class BellhavenScraper:
    def __init__(self, base_url: str, fetcher=None, min_locations: int = 30, timeout: int = 12, retries: int = 3):
        self.base_url = base_url.rstrip("/")
        self.fetcher = fetcher or self.fetch
        self.min_locations = min_locations
        self.timeout = timeout
        self.retries = retries

    def fetch(self, url: str) -> str:
        last_error = None
        for attempt in range(self.retries):
            try:
                request = Request(url, headers={"User-Agent": "bellhaven-reconciler/0.1"})
                with urlopen(request, timeout=self.timeout) as response:
                    return response.read().decode("utf-8", "replace")
            except Exception as exc:
                last_error = exc
                time.sleep(0.25 * (attempt + 1))
        raise RuntimeError(f"failed to fetch {url}: {last_error}")

    def discover_links(self) -> list[str]:
        queue = [self.base_url + "/", self.base_url + "/communities"]
        seen_pages: set[str] = set()
        community_links: set[str] = set()
        while queue:
            page_url = queue.pop(0)
            if page_url in seen_pages:
                continue
            seen_pages.add(page_url)
            parser = LinkParser()
            parser.feed(self.fetcher(page_url))
            for href in parser.links:
                absolute = urljoin(page_url, href)
                parsed = urlparse(absolute)
                path = parsed.path
                if path.startswith("/communities/"):
                    community_links.add(path)
                elif path == "/communities" and parsed.query.startswith("page="):
                    queue.append(self.base_url + path + "?" + parsed.query)
        return sorted(community_links)

    def parse_detail(self, path: str, markup: str) -> WebsiteLocation:
        text = html.unescape(markup)
        slug = path.rstrip("/").split("/")[-1]
        name = self._tag_text(text, "h1")
        address_block = self._dt_dd(text, "Address")
        parts = [collapse(re.sub(r"<[^>]+>", " ", p)) for p in re.split(r"<br\s*/?>", address_block, flags=re.I)]
        street = parts[0]
        city_state_zip = parts[1] if len(parts) > 1 else ""
        match = re.search(r"(.+?),\s*([A-Z]{2})\s+(\d{5})", city_state_zip)
        city, state, zip_code = (match.group(1), match.group(2), match.group(3)) if match else ("", "", "")
        care_html = self._dt_dd(text, "Care Offerings")
        care = [collapse(re.sub(r"<[^>]+>", " ", m)) for m in re.findall(r'<span class="badge">(.*?)</span>', care_html, flags=re.I | re.S)]
        if not care:
            care = [collapse(re.sub(r"<[^>]+>", " ", care_html))]
        return WebsiteLocation(
            slug=slug,
            source_url=self.base_url + path,
            name=name,
            street=street,
            city=city,
            state=state,
            zip=zip_code,
            care_offerings=[c for c in care if c],
            phone=collapse(re.sub(r"<[^>]+>", " ", self._dt_dd(text, "Phone"))),
            administrator=collapse(re.sub(r"<[^>]+>", " ", self._dt_dd(text, "Administrator"))),
        )

    def scrape(self) -> list[WebsiteLocation]:
        locations = [self.parse_detail(path, self.fetcher(self.base_url + path)) for path in self.discover_links()]
        self.validate_locations(locations)
        return locations

    def validate_locations(self, locations: list[WebsiteLocation]) -> None:
        if len(locations) < self.min_locations:
            raise IncompleteScrapeError(f"scrape returned {len(locations)} locations, below minimum {self.min_locations}")

    def _tag_text(self, text: str, tag: str) -> str:
        match = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", text, flags=re.I | re.S)
        return collapse(re.sub(r"<[^>]+>", " ", match.group(1))) if match else ""

    def _dt_dd(self, text: str, label: str) -> str:
        match = re.search(rf"<dt>\s*{re.escape(label)}\s*</dt>\s*<dd>(.*?)</dd>", text, flags=re.I | re.S)
        return match.group(1) if match else ""
