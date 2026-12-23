#!/usr/bin/env python3
"""Find likely State Council holiday notices for human review."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FEED_URL = "https://www.gov.cn/pushinfo/v150203/index.htm"
DEFAULT_OUTPUT = ROOT / "data" / "china_notice_candidates.json"
USER_AGENT = "global-chinese-holidays/1.0 (+https://github.com/valley0521/global-chinese-holidays)"
NOTICE_TERMS = ("放假安排", "节假日安排", "假期安排", "节日放假")


def _text(element: ET.Element, *names: str) -> str:
    for child in element.iter():
        if child.tag.rsplit("}", 1)[-1].lower() in names and child.text:
            return child.text.strip()
    return ""


def parse_notice_feed(xml_content: bytes, year: int, feed_url: str) -> list[dict]:
    root = ET.fromstring(xml_content)
    candidates = []
    seen = set()
    for entry in root.iter():
        if entry.tag.rsplit("}", 1)[-1].lower() not in {"item", "entry"}:
            continue
        title = _text(entry, "title")
        if str(year) not in title or not any(term in title for term in NOTICE_TERMS):
            continue
        link_element = next((
            child for child in entry
            if child.tag.rsplit("}", 1)[-1].lower() == "link"
        ), None)
        link = ""
        if link_element is not None:
            link = (link_element.attrib.get("href") or link_element.text or "").strip()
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
            "published": _text(entry, "pubdate", "published", "updated"),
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
