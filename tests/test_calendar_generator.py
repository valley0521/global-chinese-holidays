import sys
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import calendar_generator as generator
from calendar_generator import (
    Event,
    build_ics,
    easter_sunday,
    events_for_year,
    fold_line,
    lunar_date,
)


class CalendarGeneratorTests(unittest.TestCase):
    def test_easter_known_dates(self):
        self.assertEqual(easter_sunday(2027), date(2027, 3, 28))
        self.assertEqual(easter_sunday(2026), date(2026, 4, 5))

    def test_real_chinese_lunar_conversions(self):
        known_dates = [
            ((2024, 1, 1), date(2024, 2, 10)),
            ((2024, 5, 5), date(2024, 6, 10)),
            ((2024, 8, 15), date(2024, 9, 17)),
            ((2025, 1, 1), date(2025, 1, 29)),
            ((2026, 1, 1), date(2026, 2, 17)),
            ((2027, 1, 1), date(2027, 2, 6)),
        ]
        for lunar, solar in known_dates:
            with self.subTest(lunar=lunar):
                self.assertEqual(lunar_date(*lunar), solar)

    def test_events_are_scoped_to_gregorian_year_across_lunar_year_boundary(self):
        events_2025 = events_for_year(2025)
        events_2026 = events_for_year(2026)
        north_xiaonian_2025 = next(
            event for event in events_2025 if event.title == "北方小年"
        )
        north_xiaonian_2026 = next(
            event for event in events_2026 if event.title == "北方小年"
        )

        self.assertEqual(north_xiaonian_2025.day, date(2025, 1, 22))
        self.assertEqual(north_xiaonian_2026.day, date(2026, 2, 10))
        self.assertTrue(all(event.day.year == 2025 for event in events_2025))
        self.assertTrue(all(event.day.year == 2026 for event in events_2026))
        self.assertIn(
            date(2026, 2, 17),
            {event.day for event in events_2026 if event.title == "春节"},
        )

    def test_unsupported_calendar_year_fails_instead_of_omitting_lunar_events(self):
        for year in (1900, 2100):
            with self.subTest(year=year), self.assertRaisesRegex(ValueError, "complete lunar-date coverage"):
                events_for_year(year)

    def test_titles_are_chinese(self):
        ics = build_ics(events_for_year(2027), 2027, 2027)
        self.assertNotIn("SUMMARY:Christmas", ics)
        self.assertIn("SUMMARY:圣诞节", ics)
        self.assertIn("SUMMARY:国际和平日", ics)
        self.assertTrue(all(
            not any(char.isascii() and char.isalpha() for char in event.title)
            for event in events_for_year(2027)
        ))

    def test_ics_rejects_non_chinese_event_titles(self):
        event = Event(
            date(2027, 1, 1), "New Year's Day", "Public", "description", "source"
        )
        with self.assertRaisesRegex(ValueError, "Chinese names"):
            build_ics([event], 2027, 2027)

    def test_public_holidays_get_chinese_country_titles_and_source_names(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "country_names_zh.json").write_text(
                json.dumps({"US": "美国"}), encoding="utf-8"
            )
            (data_dir / "public_holidays.json").write_text(json.dumps({
                "holidays": [
                    {
                        "date": "2027-01-01",
                        "countryCode": "US",
                        "localName": "New Year's Day",
                        "name": "New Year's Day",
                        "counties": None,
                    },
                    {
                        "date": "2027-01-01",
                        "countryCode": "US",
                        "localName": "State Observance",
                        "name": "State Observance",
                        "counties": ["US-CA"],
                    },
                ]
            }), encoding="utf-8")
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                events = generator.public_holiday_events(2027)
            finally:
                generator.DATA = original_data

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].title, "美国公共假日")
        self.assertIn("New Year's Day", events[0].description)
        self.assertIn("US-CA", events[0].description)
        self.assertEqual(events[0].day, date(2027, 1, 1))

    def test_china_official_events_require_official_notice_and_include_workdays(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "china_official_calendar.json").write_text(json.dumps({
                "years": {
                    "2027": {
                        "notice_url": "https://www.gov.cn/example",
                        "holidays": [
                            {"date": "2027-01-01", "title": "元旦假期"}
                        ],
                        "make_up_working_days": [
                            {"date": "2027-01-09"}
                        ],
                    }
                }
            }), encoding="utf-8")
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                events = generator.china_official_events(2027)
            finally:
                generator.DATA = original_data

        self.assertEqual([event.title for event in events], ["元旦假期", "调休上班"])
        self.assertEqual(events[1].category, "中国调休工作日")

    def test_china_official_events_reject_unverified_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "china_official_calendar.json").write_text(json.dumps({
                "years": {
                    "2027": {
                        "notice_url": "https://example.com/notice",
                        "holidays": [],
                        "make_up_working_days": [],
                    }
                }
            }), encoding="utf-8")
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                with self.assertRaisesRegex(ValueError, "official gov.cn notice"):
                    generator.china_official_events(2027)
            finally:
                generator.DATA = original_data

    def test_ics_uses_all_day_exclusive_end_and_crlf(self):
        event = Event(
            date(2027, 2, 6), "春节", "中国传统节日", "农历新年。", "测试来源"
        )
        ics = build_ics([event], 2027, 2027)
        self.assertIn("DTSTART;VALUE=DATE:20270206\r\n", ics)
        self.assertIn("DTEND;VALUE=DATE:20270207\r\n", ics)
        self.assertTrue(ics.endswith("\r\n"))
        self.assertNotIn("\n", ics.replace("\r\n", ""))
        self.assertIn("VERSION:2.0\r\n", ics)
        unfolded = ics.replace("\r\n ", "")
        self.assertIn(
            f"SOURCE;VALUE=URI:{generator.SUBSCRIPTION_URL}\r\n", unfolded
        )
        self.assertIn("UID:", ics)
        self.assertIn("DTSTAMP:", ics)

    def test_ics_uids_are_stable_across_generations(self):
        events = events_for_year(2027)
        first_uids = [
            line for line in build_ics(events, 2027, 2027).split("\r\n")
            if line.startswith("UID:")
        ]
        second_uids = [
            line for line in build_ics(events, 2027, 2027).split("\r\n")
            if line.startswith("UID:")
        ]
        self.assertEqual(first_uids, second_uids)
        self.assertEqual(len(first_uids), len(set(first_uids)))

    def test_utf8_line_folding_limit(self):
        folded = fold_line("SUMMARY:" + "国际节日" * 30)
        for line in folded.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)
        for continuation in folded.split("\r\n")[1:]:
            self.assertTrue(continuation.startswith(" "))


if __name__ == "__main__":
    unittest.main()
