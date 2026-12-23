#!/usr/bin/env python3
"""Find likely State Council holiday notices for human review."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FEED_URL = "https://www.gov.cn/pushinfo/v150203/index.htm"
DEFAULT_OUTPUT = ROOT / "data" / "china_notice_candidates.json"
USER_AGENT = "global-chinese-holidays/1.0 (+https://github.com/valley0521/global-chinese-holidays)"
NOTICE_TERMS = ("放假安排", "节假日安排", "假期安排", "节日放假")


class NoticeFeedParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.entries: list[dict[str, str]] = []
        self.current: dict[str, str] | None = None
        self.field: str | None = None
        self.field_tag: str | None = None
        self.field_text: list[str] = []
        self.anchor: dict[str, str] | None = None
        self.anchor_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.rsplit(":", 1)[-1].lower()
        attributes = dict(attrs)
        if tag in {"item", "entry"} and self.current is None:
            self.current = {}
        elif self.current is not None and tag in {
            "title", "link", "pubdate", "published", "updated"
        }:
            self.field_tag = tag
            self.field = "published" if tag in {
                "pubdate", "published", "updated"
            } else tag
            self.field_text = []
            if tag == "link" and attributes.get("href"):
                self.current["link"] = attributes["href"] or ""
        elif self.current is None and tag == "a":
            self.anchor = {"link": attributes.get("href") or ""}
            self.anchor_text = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self.field is not None:
            self.field_text.append(data)
        if self.anchor is not None:
            self.anchor_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.rsplit(":", 1)[-1].lower()
        if self.current is not None and tag == self.field_tag:
            self.current[self.field] = "".join(self.field_text).strip()
            self.field = None
            self.field_tag = None
            self.field_text = []
        if self.current is not None and tag in {"item", "entry"}:
            self.entries.append(self.current)
            self.current = None
            self.field = None
        elif self.anchor is not None and tag == "a":
            self.anchor["title"] = " ".join(
                "".join(self.anchor_text).split()
            )
            self.entries.append(self.anchor)
            self.anchor = None
            self.anchor_text = []


def parse_notice_feed(xml_content: bytes, year: int, feed_url: str) -> list[dict]:
    parser = NoticeFeedParser()
    try:
        content = xml_content.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = xml_content.decode("gb18030")
    parser.feed(content)
    parser.close()
    candidates = []
    seen = set()
    for entry in parser.entries:
        title = entry.get("title", "").strip()
        if str(year) not in title or not any(term in title for term in NOTICE_TERMS):
            continue
        link = urljoin(feed_url, entry.get("link", "").strip())
        host = urlparse(link).hostname or ""
        if (
            urlparse(link).scheme != "https"
            or not (host == "gov.cn" or host.endswith(".gov.cn"))
            or link in seen
        ):
            continue
        seen.add(link)
        candidates.append({
            "year": year,
            "title": title,
            "url": link,
            "published": entry.get("published", ""),
            "feed_url": feed_url,
        })
    return sorted(candidates, key=lambda item: (item["published"], item["url"]))


def fetch_feed(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"Accept": "application/rss+xml, application/atom+xml, application/xml",
                      "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"Unexpected HTTP status {response.status} for {url}")
        return response.read()


def update_candidates(output: Path, year: int, feed_url: str) -> int:
    previous = (
        json.loads(output.read_text(encoding="utf-8"))
        if output.exists()
        else {"candidates": []}
    )
    candidates = previous.get("candidates", [])
    known_urls = {item["url"] for item in candidates}
    new_items = [
        item for item in parse_notice_feed(fetch_feed(feed_url), year, feed_url)
        if item["url"] not in known_urls
    ]
    if not new_items and output.exists():
        return 0
    merged = candidates + new_items
    result = {
        "feed_url": feed_url,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "candidates": merged,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return len(new_items)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--feed-url", default=DEFAULT_FEED_URL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    added = update_candidates(args.output, args.year, args.feed_url)
    print(f"Found {added} new official-notice candidate(s) for {args.year}.")


if __name__ == "__main__":
    main()
