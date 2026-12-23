import sys
import json
import shutil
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

    def test_only_china_public_holiday_records_are_generated(self):
        self.assertEqual(generator.public_holiday_events(2027), [])

    def test_solar_terms_contain_all_twenty_four_names(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            for name in ("international_days.json", "china_official_calendar.json"):
                shutil.copy(generator.DATA / name, data_dir / name)
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                terms = {
                    event.title for event in events_for_year(2027)
                    if event.category == "二十四节气"
                }
            finally:
                generator.DATA = original_data

        self.assertEqual(len(terms), 24)
        self.assertIn("立春", terms)
        self.assertIn("冬至", terms)

    def test_apple_source_dates_override_rule_dates_and_keep_event_span(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            for name in ("international_days.json", "china_official_calendar.json"):
                shutil.copy(generator.DATA / name, data_dir / name)
            (data_dir / "apple_cn_holidays.ics").write_text(
                "\r\n".join([
                    "BEGIN:VCALENDAR",
                    "BEGIN:VEVENT",
                    "DTSTART;VALUE=DATE:20270205",
                    "DTEND;VALUE=DATE:20270214",
                    "SUMMARY:春节",
                    "END:VEVENT",
                    "BEGIN:VEVENT",
                    "DTSTART;VALUE=DATE:20270204",
                    "DTEND;VALUE=DATE:20270205",
                    "SUMMARY:立春",
                    "END:VEVENT",
                    "END:VCALENDAR",
                    "",
                ]),
                encoding="utf-8",
            )
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                events = events_for_year(2027)
            finally:
                generator.DATA = original_data

        spring_festival = [event for event in events if event.title == "春节"]
        lichun = [event for event in events if event.title == "立春"]
        self.assertEqual(len(spring_festival), 1)
        self.assertEqual(spring_festival[0].day, date(2027, 2, 5))
        self.assertEqual(spring_festival[0].end_day, date(2027, 2, 14))
        self.assertEqual(len(lichun), 1)
        self.assertEqual(lichun[0].day, date(2027, 2, 4))
        feed = build_ics([spring_festival[0]], 2027, 2027)
        self.assertIn("DTSTART;VALUE=DATE:20270205\r\n", feed)
        self.assertIn("DTEND;VALUE=DATE:20270214\r\n", feed)

    def test_apple_source_handles_folded_chinese_summaries_and_escaped_text(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "apple_cn_holidays.ics").write_text(
                "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
                "DTSTART;VALUE=DATE:20270101\r\n"
                "SUMMARY;LANGUAGE=zh-CN:国际新年\\,纪\r\n"
                " 念\r\n"
                "END:VEVENT\r\nEND:VCALENDAR\r\n",
                encoding="utf-8",
            )
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                events = generator.apple_calendar_events(2027)
            finally:
                generator.DATA = original_data

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].title, "国际新年,纪念")

    def test_apple_yearly_recurrence_respects_count_and_event_span(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "apple_cn_holidays.ics").write_text(
                "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
                "DTSTART;VALUE=DATE:20250101\r\n"
                "DTEND;VALUE=DATE:20250103\r\n"
                "RRULE:FREQ=YEARLY;COUNT=3\r\n"
                "SUMMARY:元旦\r\n"
                "END:VEVENT\r\nEND:VCALENDAR\r\n",
                encoding="utf-8",
            )
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                occurrence = generator.apple_calendar_events(2027)
                after_count = generator.apple_calendar_events(2028)
            finally:
                generator.DATA = original_data

        self.assertEqual(len(occurrence), 1)
        self.assertEqual(occurrence[0].day, date(2027, 1, 1))
        self.assertEqual(occurrence[0].end_day, date(2027, 1, 3))
        self.assertEqual(after_count, [])

    def test_apple_chinese_title_alias_suppresses_duplicate_rule_event(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            for name in ("international_days.json", "china_official_calendar.json"):
                shutil.copy(generator.DATA / name, data_dir / name)
            (data_dir / "apple_cn_holidays.ics").write_text(
                "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
                "DTSTART;VALUE=DATE:20270206\r\n"
                "SUMMARY:农历新年\r\n"
                "END:VEVENT\r\nEND:VCALENDAR\r\n",
                encoding="utf-8",
            )
            original_data = generator.DATA
            generator.DATA = data_dir
            try:
                events = events_for_year(2027)
            finally:
                generator.DATA = original_data

        spring_festival_events = [
            event for event in events
            if generator._canonical_title(event.title) == "春节"
        ]
        self.assertEqual(len(spring_festival_events), 1)
        self.assertEqual(spring_festival_events[0].title, "农历新年")
        self.assertEqual(spring_festival_events[0].day, date(2027, 2, 6))

    def test_verified_2027_china_official_holiday_and_make_up_dates(self):
        events = generator.china_official_events(2027)
        holidays = {event.day for event in events if event.category == "中国法定节假日"}
        make_up = {event.day for event in events if event.category == "中国调休工作日"}
        self.assertEqual(holidays, {
            date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3),
            *[date(2027, 2, day) for day in range(5, 14)],
            date(2027, 4, 3), date(2027, 4, 4), date(2027, 4, 5),
            *[date(2027, 5, day) for day in range(1, 6)],
            date(2027, 6, 9), date(2027, 9, 15),
            *[date(2027, 10, day) for day in range(1, 8)],
        })
        self.assertEqual(make_up, {
            date(2027, 1, 31), date(2027, 2, 14), date(2027, 5, 8),
            date(2027, 9, 26), date(2027, 10, 9),
        })

    def test_china_official_events_require_notice_and_exclude_make_up_days(self):
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            (data_dir / "china_official_calendar.json").write_text(json.dumps({
                "years": {
                    "2027": {
                        "notice_url": "https://www.gov.cn/example",
                        "holidays": [
                            {"date": "2027-01-01", "title": "元旦假期"}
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

        self.assertEqual([event.title for event in events], ["元旦假期"])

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
