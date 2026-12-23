import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import calendar_generator as generator
from calendar_generator import Event, build_ics, events_for_year


class CalendarGeneratorTests(unittest.TestCase):
    def test_apple_vevent_properties_are_preserved_in_merged_calendar(self):
        source = (
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:apple-fixed-id\r\n"
            "DTSTART;VALUE=DATE:20270101\r\n"
            "DTEND;VALUE=DATE:20270104\r\n"
            "SUMMARY;LANGUAGE=zh_CN:元旦（休）\r\n"
            "RRULE:FREQ=YEARLY;COUNT=3\r\n"
            "X-APPLE-UNIVERSAL-ID:preserved-property\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "apple.ics"
            path.write_text(source, encoding="utf-8")
            entries = generator.read_apple_feed(path)

        feed = build_ics([], 2027, 2030, entries)
        for original_line in (
            "UID:apple-fixed-id",
            "DTSTART;VALUE=DATE:20270101",
            "DTEND;VALUE=DATE:20270104",
            "SUMMARY;LANGUAGE=zh_CN:元旦（休）",
            "RRULE:FREQ=YEARLY;COUNT=3",
            "X-APPLE-UNIVERSAL-ID:preserved-property",
        ):
            self.assertIn(original_line + "\r\n", feed)

    def test_apple_recurring_entries_are_retained_without_expansion(self):
        source = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:recurring\r\n"
            "DTSTART;VALUE=DATE:20250101\r\n"
            "RRULE:FREQ=YEARLY;COUNT=5\r\nSUMMARY:元旦\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "apple.ics"
            path.write_text(source, encoding="utf-8")
            entries = generator.read_apple_feed(path)

        self.assertEqual(len(entries), 1)
        self.assertIn("RRULE:FREQ=YEARLY;COUNT=5", entries[0].raw_lines)
        self.assertEqual(
            generator.apple_titles_for_year(entries, 2029), {"元旦"}
        )
        self.assertEqual(generator.apple_titles_for_year(entries, 2030), set())

    def test_apple_title_alias_prevents_duplicate_international_observance(self):
        source = (
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:women\r\n"
            "DTSTART;VALUE=DATE:20270308\r\nSUMMARY:妇女节\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "apple.ics"
            path.write_text(source, encoding="utf-8")
            entries = generator.read_apple_feed(path)

        supplements = events_for_year(2027, entries)
        self.assertNotIn("国际妇女节", {event.title for event in supplements})

    def test_apple_feed_rejects_non_chinese_or_invalid_vevents(self):
        invalid_sources = (
            "BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n",
            "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20270101\r\n"
            "SUMMARY:New Year's Day\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
        )
        for source in invalid_sources:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "apple.ics"
                path.write_text(source, encoding="utf-8")
                with self.assertRaises(ValueError):
                    generator.read_apple_feed(path)

    def test_only_declared_supplement_categories_are_generated(self):
        events = events_for_year(2027, [])
        self.assertTrue(events)
        self.assertEqual(
            {event.category for event in events},
            {"国际纪念日", "国际宗教与文化节日"},
        )
        self.assertFalse(any(
            event.category in {
                "中国传统节日", "二十四节气", "中国法定节假日", "中国调休工作日"
            }
            for event in events
        ))

    def test_international_days_include_official_names_institutions_and_sources(self):
        events = {event.title: event for event in events_for_year(2027, [])}
        event = events["世界粮食日"]
        self.assertIn("World Food Day", event.description)
        self.assertIn("粮食及农业组织", event.description)
        self.assertIn("https://www.fao.org/world-food-day", event.description)

    def test_regional_holidays_are_labeled_and_date_rules_work(self):
        events = {event.title: event for event in events_for_year(2027, [])}
        thanksgiving = events["美国·感恩节"]
        self.assertEqual(thanksgiving.day, date(2027, 11, 25))
        self.assertIn("美国", thanksgiving.description)

    def test_western_easter_dates_are_computed_with_region_context(self):
        events = {event.title: event for event in events_for_year(2027, [])}
        self.assertEqual(events["西方基督宗教·耶稣受难日"].day, date(2027, 3, 26))
        self.assertEqual(events["西方基督宗教·复活节"].day, date(2027, 3, 28))
        self.assertIn("东方教会日期可能不同", events["西方基督宗教·复活节"].description)

    def test_variable_religious_dates_are_estimates_with_uncertainty_notes(self):
        events = {event.title: event for event in events_for_year(2026, [])}
        eid = events["穆斯林社群·开斋节（推算）"]
        diwali = events["印度·排灯节（日期估算）"]
        hanukkah = events["犹太传统·光明节"]
        self.assertEqual(eid.day, date(2026, 3, 20))
        self.assertIn("观月", eid.description)
        self.assertEqual(diwali.day, date(2026, 11, 9))
        self.assertIn("可能相差一天", diwali.description)
        self.assertEqual(hanukkah.day, date(2026, 12, 4))
        self.assertEqual(hanukkah.end_day, date(2026, 12, 12))

    def test_islamic_and_hebrew_calendar_regression_dates(self):
        self.assertEqual(
            generator.islamic_date_in_gregorian_year(2026, 10, 1),
            date(2026, 3, 20),
        )
        self.assertEqual(
            generator._hebrew_date_in_gregorian_year(2025, 7, 1),
            date(2025, 9, 22),
        )

    def test_diwali_estimate_tracks_indian_new_moon(self):
        self.assertEqual(generator.diwali_approximation(2027), date(2027, 10, 29))

    def test_ics_uses_crlf_stable_uids_and_all_day_exclusive_ends(self):
        event = Event(
            date(2027, 12, 24), "犹太传统·光明节", "国际宗教与文化节日",
            "八夜节期。", "https://example.org", date(2028, 1, 1),
        )
        first = build_ics([event], 2027, 2027)
        second = build_ics([event], 2027, 2027)
        self.assertIn("DTSTART;VALUE=DATE:20271224\r\n", first)
        self.assertIn("DTEND;VALUE=DATE:20280101\r\n", first)
        self.assertIn("UID:", first)
        self.assertEqual(
            [line for line in first.split("\r\n") if line.startswith("UID:")],
            [line for line in second.split("\r\n") if line.startswith("UID:")],
        )
        self.assertNotIn("\n", first.replace("\r\n", ""))
        self.assertTrue(first.endswith("\r\n"))

    def test_line_folding_preserves_spaces_without_trailing_whitespace(self):
        original = (
            "DESCRIPTION:"
            + "International Day for Elimination of Racial Discrimination " * 3
            + "end"
        )
        folded = generator.fold_line(original)
        lines = folded.split("\r\n")
        unfolded = lines[0] + "".join(line[1:] for line in lines[1:])
        self.assertEqual(unfolded, original)
        self.assertTrue(all(not line.endswith(" ") for line in lines))
        self.assertTrue(all(len(line.encode("utf-8")) <= 75 for line in lines))

    def test_supplemental_titles_must_be_chinese(self):
        event = Event(
            date(2027, 1, 1), "New Year's Day", "Cultural", "description", "source"
        )
        with self.assertRaisesRegex(ValueError, "Chinese names"):
            build_ics([event], 2027, 2027)

    def test_data_files_are_valid_json_and_have_complete_metadata(self):
        for filename in ("international_days.json", "cultural_days.json"):
            records = json.loads((generator.DATA / filename).read_text(encoding="utf-8"))
            self.assertTrue(records)
            for record in records:
                self.assertTrue(record["title"])
                self.assertTrue(record["official_name"])
                self.assertTrue(record["establishing_body"])
                self.assertTrue(record["date_rule"]["type"])
                self.assertTrue(record["date_note"])
                self.assertTrue(record["source"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
