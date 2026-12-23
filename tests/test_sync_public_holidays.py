import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sync_public_holidays as sync


class PublicHolidaySyncTests(unittest.TestCase):
    def test_country_name_catalog_uses_chinese_labels(self):
        country_names = json.loads(
            (sync.ROOT / "data" / "country_names_zh.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertGreaterEqual(len(country_names), 200)
        self.assertTrue(all(
            not any(char.isascii() and char.isalpha() for char in name)
            for name in country_names.values()
        ))

    def test_refresh_fetches_all_countries_and_keeps_public_holidays(self):
        country_data = [
            {"countryCode": "US", "name": "United States"},
            {"countryCode": "CN", "name": "China"},
        ]

        def fake_fetch(url):
            if url.endswith("/AvailableCountries"):
                return country_data
            if "/PublicHolidays/" in url:
                year = int(url.split("/")[-2])
                code = url.split("/")[-1]
                return [
                    {
                        "date": f"{year}-01-01",
                        "countryCode": code,
                        "localName": "New Year's Day",
                        "name": "New Year's Day",
                        "counties": None,
                        "types": ["Public"],
                    },
                    {
                        "date": f"{year}-01-02",
                        "countryCode": code,
                        "localName": "Observance",
                        "name": "Observance",
                        "counties": None,
                        "types": ["Observance"],
                    },
                ]
            self.fail(f"Unexpected URL: {url}")

        with patch.object(sync, "fetch_json", side_effect=fake_fetch):
            data = sync.refresh("https://example.test/api/v3", [2026, 2027])

        self.assertEqual(data["years"], [2026, 2027])
        self.assertEqual(data["supported_countries"], ["CN", "US"])
        self.assertEqual(len(data["holidays"]), 4)
        self.assertTrue(all(item["date"].endswith("-01-01") for item in data["holidays"]))

    def test_refresh_fails_if_a_country_has_no_chinese_name(self):
        with tempfile.TemporaryDirectory() as directory:
            original_root = sync.ROOT
            data_dir = Path(directory) / "data"
            data_dir.mkdir()
            (data_dir / "country_names_zh.json").write_text(
                json.dumps({"US": "美国"}), encoding="utf-8"
            )
            sync.ROOT = Path(directory)
            try:
                with patch.object(sync, "fetch_json", return_value=[
                    {"countryCode": "ZZ", "name": "Unknown"}
                ]):
                    with self.assertRaisesRegex(ValueError, "Simplified Chinese"):
                        sync.refresh("https://example.test/api/v3", [2027])
            finally:
                sync.ROOT = original_root

    def test_fetch_country_year_rejects_malformed_response(self):
        with patch.object(sync, "fetch_json", return_value=[{"date": "2027-01-01"}]):
            with self.assertRaisesRegex(ValueError, "missing fields"):
                sync.fetch_country_year("https://example.test/api/v3", 2027, "US")

    def test_change_report_records_added_removed_and_year_window(self):
        old_record = {"date": "2027-01-01", "countryCode": "US", "localName": "Old"}
        new_record = {"date": "2027-01-01", "countryCode": "US", "localName": "New"}
        report = sync.build_change_report(
            {"years": [2026, 2027], "holidays": [old_record]},
            {
                "generated_at": "2026-12-23T00:00:00+00:00",
                "source": "https://date.nager.at/",
                "years": [2027, 2028],
                "holidays": [new_record],
            },
        )

        self.assertEqual(report["previous_years"], [2026, 2027])
        self.assertEqual(report["years"], [2027, 2028])
        self.assertEqual(report["added"], [new_record])
        self.assertEqual(report["removed"], [old_record])
        self.assertEqual((report["added_count"], report["removed_count"]), (1, 1))

    def test_empty_sync_preserves_last_nonempty_change_report(self):
        previous_report = {
            "added_count": 1,
            "removed_count": 0,
            "added": [{"countryCode": "US"}],
            "removed": [],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "changes.json"
            original = json.dumps(previous_report)
            path.write_text(original, encoding="utf-8")
            empty_report = {
                "added_count": 0,
                "removed_count": 0,
                "added": [],
                "removed": [],
            }

            written = sync.write_change_report(path, empty_report)

            self.assertFalse(written)
            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
