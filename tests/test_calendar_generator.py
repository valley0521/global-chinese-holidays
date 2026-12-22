import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import calendar_generator as generator
from calendar_generator import build_ics, easter_sunday, events_for_year, fold_line


class FakeLunarDate:
    def __init__(self, year, month, day):
        self.year, self.month, self.day = year, month, day
    def toSolarDate(self):
        # Test-only date placeholder. It does not validate lunar conversion.
        return date(self.year, self.month, min(self.day, 28))


def test_easter_known_dates():
    assert easter_sunday(2027) == date(2027, 3, 28)
    assert easter_sunday(2026) == date(2026, 4, 5)


def test_curated_titles_are_present(monkeypatch):
    monkeypatch.setattr(generator, "LunarDate", FakeLunarDate)
    titles = {event.title for event in events_for_year(2027)}
    assert {"春节", "端午节", "中秋节", "七夕节", "复活节", "圣诞节"}.issubset(titles)


def test_titles_are_chinese(monkeypatch):
    monkeypatch.setattr(generator, "LunarDate", FakeLunarDate)
    ics = build_ics(events_for_year(2027), 2027, 2027)
    assert "SUMMARY:Christmas" not in ics
    assert "SUMMARY:圣诞节" in ics


def test_ics_uses_exclusive_end_and_crlf(monkeypatch):
    monkeypatch.setattr(generator, "LunarDate", FakeLunarDate)
    event = events_for_year(2027)[0]
    ics = build_ics([event], 2027, 2027)
    assert "DTSTART;VALUE=DATE:" in ics
    assert "DTEND;VALUE=DATE:" in ics
    assert "\r\n" in ics
    assert "DTSTAMP:" in ics


def test_utf8_line_folding_limit():
    folded = fold_line("SUMMARY:" + "国际节日" * 30)
    for line in folded.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75


def test_real_lunar_conversion_when_dependency_is_installed():
    if generator.LunarDate is None:
        import pytest
        pytest.skip("lunardate is not installed in this offline environment")
    assert generator.LunarDate(2027, 1, 1).toSolarDate() == date(2027, 2, 6)
