import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import check_china_notices as monitor


class ChinaNoticeMonitorTests(unittest.TestCase):
    def test_only_matching_official_notice_links_become_candidates(self):
        feed = """<?xml version="1.0"?>
        <rss><channel>
          <item><title>国务院办公厅关于2027年部分节假日安排的通知</title>
            <link>https://www.gov.cn/zhengce/content/2026-11/05/content_123.htm</link>
            <pubDate>Wed, 05 Nov 2026 10:00:00 GMT</pubDate></item>
          <item><title>2027年放假安排预测</title>
            <link>https://example.com/holiday</link></item>
          <item><title>2026年节假日安排</title>
            <link>https://www.gov.cn/example</link></item>
        </channel></rss>""".encode("utf-8")

        candidates = monitor.parse_notice_feed(
            feed, 2027, "https://www.gov.cn/pushinfo/v150203/index.htm"
        )

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["year"], 2027)
        self.assertEqual(
            candidates[0]["url"],
            "https://www.gov.cn/zhengce/content/2026-11/05/content_123.htm",
        )

    def test_atom_feed_is_supported(self):
        feed = """<feed xmlns="http://www.w3.org/2005/Atom">
          <entry><title>2028年节假日安排通知</title>
            <link href="https://www.gov.cn/notice/2028.htm" />
            <updated>2027-11-01</updated></entry>
        </feed>""".encode("utf-8")

        candidates = monitor.parse_notice_feed(
            feed, 2028, "https://www.gov.cn/rss.xml"
        )

        self.assertEqual(candidates[0]["published"], "2027-11-01")

    def test_html_notice_listing_is_supported(self):
        feed = """<html><body>
          <a href="/zhengce/2027.htm">国务院办公厅关于2027年节假日安排的通知</a>
        </body></html>""".encode("utf-8")

        candidates = monitor.parse_notice_feed(
            feed, 2027, "https://www.gov.cn/pushinfo/v150203/index.htm"
        )

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["url"], "https://www.gov.cn/zhengce/2027.htm")

    def test_update_candidates_is_idempotent(self):
        feed = """<rss><channel>
          <item><title>2027年节假日安排</title>
            <link>https://www.gov.cn/notice/2027.htm</link></item>
        </channel></rss>""".encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "candidates.json"
            with patch.object(monitor, "fetch_feed", return_value=feed):
                self.assertEqual(
                    monitor.update_candidates(output, 2027, "https://www.gov.cn/rss.xml"),
                    1,
                )
                previous_content = output.read_text(encoding="utf-8")
                self.assertEqual(
                    monitor.update_candidates(output, 2027, "https://www.gov.cn/rss.xml"),
                    0,
                )
            self.assertEqual(output.read_text(encoding="utf-8"), previous_content)
            self.assertEqual(
                len(json.loads(previous_content)["candidates"]), 1
            )


if __name__ == "__main__":
    unittest.main()
