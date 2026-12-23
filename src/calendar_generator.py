#!/usr/bin/env python3
"""Merge Apple's China calendar with curated international observances."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

try:
    from lunardate import LunarDate
except ImportError:
    LunarDate = None

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs"
DATA = ROOT / "data"
CALENDAR_NAME = "全球节日中文日历"
SUBSCRIPTION_URL = "https://valley0521.github.io/global-chinese-holidays/global.ics"
APPLE_SOURCE_URL = "https://calendars.icloud.com/holidays/cn_zh.ics"
HEBREW_EPOCH = 347995.5


@dataclass(frozen=True)
class AppleEntry:
    title: str
    start: date
    end: date
    recurrence: str | None
    raw_lines: tuple[str, ...]


@dataclass(frozen=True)
class Event:
    day: date
    title: str
    category: str
    description: str
    source: str
    end_day: date | None = None


def nth_weekday(year: int, month: int, weekday: int, occurrence: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(
        days=(weekday - first.weekday()) % 7 + 7 * (occurrence - 1)
    )


def easter_sunday(year: int) -> date:
    """Western Gregorian Easter, using the Meeus/Jones/Butcher algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _sun_ecliptic_longitude(julian_day: float) -> float:
    days = julian_day - 2451545.0
    mean_longitude = (280.46646 + 0.9856474 * days) % 360.0
    mean_anomaly = math.radians((357.52911 + 0.98560028 * days) % 360.0)
    equation = (
        (1.914602 - 0.004817 * days / 36525.0 - 0.000014 * (days / 36525.0) ** 2)
        * math.sin(mean_anomaly)
        + (0.019993 - 0.000101 * (days / 36525.0))
        * math.sin(2 * mean_anomaly)
        + 0.000289 * math.sin(3 * mean_anomaly)
    )
    return (
        mean_longitude + equation - 0.00569
        - 0.00478 * math.sin(math.radians(125.04 - 0.052954 * days))
    ) % 360.0


def _julian_day(date_value: date) -> float:
    moment = datetime(
        date_value.year, date_value.month, date_value.day, 12, tzinfo=timezone.utc
    )
    return moment.timestamp() / 86400 + 2440587.5


def solar_term_date(year: int, title: str) -> date:
    target_angles = {"清明": 15, "夏至": 90, "立秋": 135, "秋分": 180, "冬至": 270}
    try:
        target = target_angles[title]
    except KeyError as exc:
        raise ValueError(f"No solar-term fallback is defined for {title!r}.") from exc

    start = date(year - 1, 12, 1)
    end = date(year + 1, 1, 31)
    start_jd = _julian_day(start)
    end_jd = _julian_day(end)
    previous_jd = start_jd
    previous_longitude = _sun_ecliptic_longitude(previous_jd)
    for step in range(1, int(end_jd - start_jd) + 1):
        current_jd = start_jd + step
        current_longitude = _sun_ecliptic_longitude(current_jd)
        previous_phase = (previous_longitude - target) % 360
        current_phase = (current_longitude - target) % 360
        if previous_phase > 180 and current_phase < 180:
            low, high = previous_jd, current_jd
            for _ in range(30):
                middle = (low + high) / 2
                phase = (_sun_ecliptic_longitude(middle) - target) % 360
                if phase > 180:
                    low = middle
                else:
                    high = middle
            utc = datetime.fromtimestamp(
                ((low + high) / 2 - 2440587.5) * 86400, timezone.utc
            )
            china_day = (utc + timedelta(hours=8)).date()
            if china_day.year == year:
                return china_day
        previous_jd = current_jd
        previous_longitude = current_longitude
    raise ValueError(f"Could not calculate {title} for {year}.")


def _ics_date(value: str) -> date:
    value = value.strip()
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").date()
    if re.fullmatch(r"\d{8}T\d{6}Z?", value):
        return datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S").date()
    raise ValueError(f"Unsupported Apple ICS date value: {value!r}")


def _unescape_ics_text(value: str) -> str:
    replacements = {"\\": "\\", ",": ",", ";": ";", "n": "\n", "N": "\n"}
    return re.sub(r"\\([\\,;nN])", lambda match: replacements[match.group(1)], value)


def _unfold(lines: Iterable[str]) -> list[str]:
    result: list[str] = []
    for line in lines:
        if line.startswith((" ", "\t")):
            if not result:
                raise ValueError("Invalid ICS continuation line without a prior line.")
            result[-1] += line[1:]
        else:
            result.append(line)
    return result


def _properties(raw_lines: Iterable[str]) -> dict[str, str]:
    properties: dict[str, str] = {}
    for line in _unfold(raw_lines):
        if ":" not in line or line in {"BEGIN:VEVENT", "END:VEVENT"}:
            continue
        name, value = line.split(":", 1)
        name = name.split(";", 1)[0].upper()
        if name in {"SUMMARY", "DTSTART", "DTEND", "RRULE"}:
            properties[name] = _unescape_ics_text(value)
    return properties


def _recurrence_date(start: date, rule: str, target_year: int) -> date | None:
    parts: dict[str, str] = {}
    for component in rule.split(";"):
        if "=" not in component:
            raise ValueError(f"Unsupported Apple holiday recurrence rule: {rule}")
        name, value = component.split("=", 1)
        name = name.upper()
        if name in parts:
            raise ValueError(f"Duplicate Apple holiday recurrence component: {name}")
        parts[name] = value
    if parts.get("FREQ") != "YEARLY" or set(parts) - {
        "FREQ", "COUNT", "UNTIL", "INTERVAL"
    }:
        raise ValueError(f"Unsupported Apple holiday recurrence rule: {rule}")

    interval = int(parts.get("INTERVAL", "1"))
    count = int(parts["COUNT"]) if "COUNT" in parts else None
    until = _ics_date(parts["UNTIL"]) if "UNTIL" in parts else None
    if interval < 1 or (count is not None and count < 1):
        raise ValueError(f"Invalid Apple holiday recurrence rule: {rule}")

    occurrence_count = 0
    year = start.year
    while year <= target_year:
        try:
            occurrence = date(year, start.month, start.day)
        except ValueError:
            year += interval
            continue
        occurrence_count += 1
        if count is not None and occurrence_count > count:
            return None
        if until is not None and occurrence > until:
            return None
        if year == target_year:
            return occurrence
        year += interval
    return None


def read_apple_feed(path: Path) -> list[AppleEntry]:
    physical_lines = path.read_text(encoding="utf-8-sig").splitlines()
    if "BEGIN:VCALENDAR" not in physical_lines or "END:VCALENDAR" not in physical_lines:
        raise ValueError(f"Apple source is not a valid VCALENDAR feed: {path}")

    entries: list[AppleEntry] = []
    current: list[str] | None = None
    for line in physical_lines:
        if line == "BEGIN:VEVENT":
            if current is not None:
                raise ValueError("Nested VEVENT in Apple's calendar feed.")
            current = [line]
            continue
        if current is None:
            continue
        current.append(line)
        if line != "END:VEVENT":
            continue

        properties = _properties(current)
        if not properties.get("SUMMARY") or not properties.get("DTSTART"):
            raise ValueError("Apple VEVENT must contain SUMMARY and DTSTART.")
        title = properties["SUMMARY"].strip()
        if any(char.isascii() and char.isalpha() for char in title):
            raise ValueError(f"Apple event title is not Chinese: {title}")
        start = _ics_date(properties["DTSTART"])
        end = _ics_date(properties["DTEND"]) if properties.get("DTEND") else start + timedelta(days=1)
        if end <= start:
            raise ValueError(f"Apple event has invalid end date: {title}")
        recurrence = properties.get("RRULE")
        if recurrence:
            _recurrence_date(start, recurrence, start.year)
        entries.append(AppleEntry(title, start, end, recurrence, tuple(current)))
        current = None
    if current is not None:
        raise ValueError("Apple VEVENT is missing END:VEVENT.")
    if not entries:
        raise ValueError("Apple calendar feed contains no events.")
    return entries


def _canonical_title(title: str) -> str:
    aliases = {
        "妇女节": "国际妇女节",
        "护士节": "国际护士节",
        "教师节": "中国·教师节",
        "愚人节": "欧美·愚人节",
        "白色情人节": "日本·白色情人节",
        "农民丰收节": "中国·农民丰收节",
        "丰收节": "中国·农民丰收节",
        "圣诞": "圣诞节",
        "中国·圣诞节": "圣诞节",
        "中国·平安夜": "平安夜",
        "中国·春节": "春节",
        "中国·除夕": "除夕",
        "中国·元宵节": "元宵节",
        "元宵": "元宵节",
        "中国·龙抬头": "龙抬头",
        "中国·上巳节": "上巳节",
        "中国·端午节": "端午节",
        "中国·七夕节": "七夕节",
        "中国·中元节": "中元节",
        "中元": "中元节",
        "中国·中秋节": "中秋节",
        "中国·重阳节": "重阳节",
        "中国·下元节": "下元节",
        "中国·腊八节": "腊八节",
        "中国北方·北小年": "北小年",
        "中国南方·南小年": "南小年",
        "中国·寒食节": "寒食节",
        "初伏": "初伏·夏",
        "中伏": "中伏·夏",
        "末伏": "末伏·夏",
        "一九": "一九·冬",
        "二九": "二九·冬",
        "三九": "三九·冬",
        "四九": "四九·冬",
        "五九": "五九·冬",
        "六九": "六九·冬",
        "七九": "七九·冬",
        "八九": "八九·冬",
        "九九": "九九·冬",
        "春節": "春节",
        "农历新年": "春节",
        "中国新年": "春节",
        "中国春节": "春节",
        "元旦节": "元旦",
        "腊八": "腊八节",
        "北方小年": "北小年",
        "南方小年": "南小年",
        "中秋": "中秋节",
        "端午": "端午节",
        "清明": "清明节",
        "寒食": "寒食节",
    }
    normalized = re.sub(r"[（(](?:休|班)[）)]$", "", title.strip())
    return aliases.get(normalized, normalized)


def apple_titles_for_year(entries: Iterable[AppleEntry], year: int) -> set[str]:
    titles = set()
    for entry in entries:
        occurrence = (
            _recurrence_date(entry.start, entry.recurrence, year)
            if entry.recurrence
            else entry.start if entry.start.year == year else None
        )
        if occurrence is not None:
            titles.add(_canonical_title(entry.title))
    return titles


def apple_date_for_title(
    entries: Iterable[AppleEntry], year: int, title: str
) -> date | None:
    canonical = _canonical_title(title)
    for entry in entries:
        if _canonical_title(entry.title) != canonical:
            continue
        occurrence = (
            _recurrence_date(entry.start, entry.recurrence, year)
            if entry.recurrence
            else entry.start if entry.start.year == year else None
        )
        if occurrence is not None:
            return occurrence
    return None


def _solar_term_date(year: int, title: str, entries: Iterable[AppleEntry]) -> date:
    return apple_date_for_title(entries, year, title) or solar_term_date(year, title)


def chinese_lunar_date_in_year(
    gregorian_year: int, month: int, day: int
) -> date:
    if LunarDate is None:
        raise RuntimeError("Missing dependency. Install lunardate from requirements.txt.")
    for lunar_year in (gregorian_year - 1, gregorian_year):
        try:
            result = LunarDate(lunar_year, month, day).toSolarDate()
        except (ValueError, OverflowError):
            continue
        if result.year == gregorian_year:
            return result
    raise ValueError(
        f"Could not convert Chinese lunar date {month}/{day} in {gregorian_year}."
    )


def chinese_lunar_month_last_day_in_year(
    gregorian_year: int, month: int
) -> date:
    if LunarDate is None:
        raise RuntimeError("Missing dependency. Install lunardate from requirements.txt.")
    for lunar_year in (gregorian_year - 1, gregorian_year):
        for lunar_day in (30, 29):
            try:
                result = LunarDate(lunar_year, month, lunar_day).toSolarDate()
            except (ValueError, OverflowError):
                continue
            if result.year == gregorian_year:
                return result
    raise ValueError(
        f"Could not find the last day of Chinese lunar month {month} in {gregorian_year}."
    )


def _is_geng_day(day: date) -> bool:
    jdn = day.toordinal() + 1721425
    return ((jdn + 49) % 60) % 10 == 6


def sanfu_periods(year: int, entries: Iterable[AppleEntry]) -> dict[str, tuple[date, date]]:
    summer_solstice = _solar_term_date(year, "夏至", entries)
    autumn_start = _solar_term_date(year, "立秋", entries)
    geng_after_solstice = [
        day
        for offset in range(1, 41)
        if _is_geng_day(day := summer_solstice + timedelta(days=offset))
    ]
    if len(geng_after_solstice) < 4:
        raise ValueError(f"Could not determine Sanfu dates for {year}.")

    first_fu = geng_after_solstice[2]
    middle_fu = geng_after_solstice[3]
    last_fu = next(
        (
            autumn_start + timedelta(days=offset)
            for offset in range(1, 11)
            if _is_geng_day(autumn_start + timedelta(days=offset))
        ),
        None,
    )
    if last_fu is None or (last_fu - middle_fu).days not in {10, 20}:
        raise ValueError(f"Invalid Sanfu interval for {year}.")
    return {
        "first": (first_fu, first_fu + timedelta(days=10)),
        "middle": (middle_fu, last_fu),
        "last": (last_fu, last_fu + timedelta(days=10)),
    }


def _islamic_to_gregorian(year: int, month: int, day: int) -> date:
    jd = (
        day
        + math.ceil(29.5 * (month - 1))
        + (year - 1) * 354
        + (3 + 11 * year) // 30
        + 1948439.5
        - 1
    )
    return date.fromordinal(round(jd - 1721424.5))


def islamic_date_in_gregorian_year(
    gregorian_year: int, month: int, day: int
) -> date:
    approximate_year = (gregorian_year - 622) * 33 // 32
    for hijri_year in range(approximate_year - 1, approximate_year + 3):
        result = _islamic_to_gregorian(hijri_year, month, day)
        if result.year == gregorian_year:
            return result
    raise ValueError(f"No Islamic date found in Gregorian year {gregorian_year}.")


def _hebrew_leap_year(year: int) -> bool:
    return (7 * year + 1) % 19 < 7


def _hebrew_delay_1(year: int) -> int:
    months = (235 * year - 234) // 19
    parts = 12084 + 13753 * months
    day = 29 * months + parts // 25920
    if (3 * (day + 1)) % 7 < 3:
        day += 1
    return day


def _hebrew_elapsed_days(year: int) -> int:
    present = _hebrew_delay_1(year)
    if _hebrew_delay_1(year + 1) - present == 356:
        return present + 2
    if present - _hebrew_delay_1(year - 1) == 382:
        return present + 1
    return present


def hebrew_date_to_gregorian(year: int, month: int, day: int) -> date:
    year_length = _hebrew_elapsed_days(year + 1) - _hebrew_elapsed_days(year)
    leap = _hebrew_leap_year(year)
    lengths = {
        7: 30,
        8: 30 if year_length % 10 == 5 else 29,
        9: 29 if year_length % 10 == 3 else 30,
        10: 29,
        11: 30,
        12: 30 if leap else 29,
        13: 29,
        1: 30,
        2: 29,
        3: 30,
        4: 29,
        5: 30,
        6: 29,
    }
    order = [7, 8, 9, 10, 11, 12] + ([13] if leap else []) + [1, 2, 3, 4, 5, 6]
    if month not in order or not 1 <= day <= lengths[month]:
        raise ValueError(f"Invalid Hebrew date: {year}-{month}-{day}")
    offset = 0
    for current_month in order:
        if current_month == month:
            break
        offset += lengths[current_month]
    jd = HEBREW_EPOCH + _hebrew_elapsed_days(year) + offset + day
    return date.fromordinal(round(jd - 1721424.5))


def _hebrew_date_in_gregorian_year(
    gregorian_year: int, month: int, day: int
) -> date:
    for hebrew_year in range(gregorian_year + 3758, gregorian_year + 3764):
        result = hebrew_date_to_gregorian(hebrew_year, month, day)
        if result.year == gregorian_year:
            return result
    raise ValueError(f"No Hebrew date found in Gregorian year {gregorian_year}.")


def _new_moon_julian_day(k: int) -> float:
    t = k / 1236.85
    t2, t3, t4 = t * t, t**3, t**4
    jde = (
        2451550.09766
        + 29.530588861 * k
        + 0.00015437 * t2
        - 0.000000150 * t3
        + 0.00000000073 * t4
    )
    e = 1 - 0.002516 * t - 0.0000074 * t2
    m = math.radians(2.5534 + 29.10535670 * k - 0.0000014 * t2 - 0.00000011 * t3)
    mp = math.radians(
        201.5643 + 385.81693528 * k + 0.0107582 * t2
        + 0.00001238 * t3 - 0.000000058 * t4
    )
    f = math.radians(
        160.7108 + 390.67050284 * k - 0.0016118 * t2
        - 0.00000227 * t3 + 0.000000011 * t4
    )
    omega = math.radians(124.7746 - 1.56375588 * k + 0.0020672 * t2 + 0.00000215 * t3)
    correction = (
        -0.40720 * math.sin(mp)
        + 0.17241 * e * math.sin(m)
        + 0.01608 * math.sin(2 * mp)
        + 0.01039 * math.sin(2 * f)
        + 0.00739 * e * math.sin(mp - m)
        - 0.00514 * e * math.sin(mp + m)
        + 0.00208 * e * e * math.sin(2 * m)
        - 0.00111 * math.sin(mp - 2 * f)
        - 0.00057 * math.sin(mp + 2 * f)
        + 0.00056 * e * math.sin(2 * mp + m)
        - 0.00042 * math.sin(3 * mp)
        + 0.00042 * e * math.sin(m + 2 * f)
        + 0.00038 * e * math.sin(m - 2 * f)
        - 0.00024 * e * math.sin(2 * mp - m)
        - 0.00017 * math.sin(omega)
    )
    return jde + correction


def diwali_approximation(year: int) -> date:
    approximate_lunation = round((year - 2000) * 12.3685)
    candidates = []
    for lunation in range(approximate_lunation - 2, approximate_lunation + 14):
        jd = _new_moon_julian_day(lunation)
        utc = datetime.fromtimestamp((jd - 2440587.5) * 86400, timezone.utc)
        india_date = (utc + timedelta(hours=5, minutes=30)).date()
        if india_date.year == year and (india_date.month, india_date.day) >= (10, 15) \
                and (india_date.month, india_date.day) <= (11, 15):
            candidates.append(india_date)
    if not candidates:
        raise ValueError(f"Could not estimate Diwali date for {year}.")
    return candidates[0]


def _date_from_rule(
    rule: dict, year: int, apple_entries: Iterable[AppleEntry] = ()
) -> date:
    rule_type = rule.get("type")
    if rule_type == "fixed":
        return date(year, rule["month"], rule["day"])
    if rule_type == "nth_weekday":
        return nth_weekday(year, rule["month"], rule["weekday"], rule["occurrence"])
    if rule_type == "western_easter_offset":
        return easter_sunday(year) + timedelta(days=rule["offset_days"])
    if rule_type == "islamic":
        return islamic_date_in_gregorian_year(year, rule["month"], rule["day"])
    if rule_type == "hebrew":
        return _hebrew_date_in_gregorian_year(year, rule["month"], rule["day"])
    if rule_type == "diwali_new_moon":
        return diwali_approximation(year)
    if rule_type == "chinese_lunar":
        return chinese_lunar_date_in_year(year, rule["month"], rule["day"])
    if rule_type == "chinese_lunar_last_day":
        return chinese_lunar_month_last_day_in_year(year, rule["month"])
    if rule_type == "solar_term":
        return _solar_term_date(year, rule["term"], apple_entries)
    if rule_type == "day_before_solar_term":
        return _solar_term_date(year, rule["term"], apple_entries) - timedelta(days=1)
    if rule_type == "sanfu":
        periods = sanfu_periods(year, apple_entries)
        try:
            return periods[rule["phase"]][0]
        except KeyError as exc:
            raise ValueError(f"Unknown Sanfu phase: {rule['phase']!r}") from exc
    if rule_type == "winter_nine":
        for solstice_year in (year - 1, year):
            winter_solstice = _solar_term_date(
                solstice_year, "冬至", apple_entries
            )
            start = winter_solstice + timedelta(days=(rule["number"] - 1) * 9)
            if start.year == year:
                return start
        raise ValueError(f"Could not determine winter nine date for {year}.")
    raise ValueError(f"Unsupported observance date rule: {rule_type!r}")


def _make_supplement(
    item: dict,
    year: int,
    category: str,
    apple_entries: Iterable[AppleEntry] = (),
) -> Event:
    day = _date_from_rule(item["date_rule"], year, apple_entries)
    details = [
        f"官方名称：{item['official_name']}",
        f"设立或传承机构：{item['establishing_body']}",
        f"地区：{item['region']}" if "region" in item else "",
        item["date_note"],
        f"来源：{item['source']}",
    ]
    rule = item["date_rule"]
    rule_type = rule["type"]
    if rule_type in {"solar_term", "day_before_solar_term"}:
        fallback_terms = (rule["term"],)
    elif rule_type == "sanfu":
        fallback_terms = ("夏至", "立秋")
    elif rule_type == "winter_nine":
        fallback_terms = ("冬至",)
    else:
        fallback_terms = ()
    if any(apple_date_for_title(apple_entries, year, term) is None
           for term in fallback_terms):
        details.append(
            "Apple 源无对应节气日期时，按太阳视黄经近似计算，日期可能有一天误差。"
        )
    description = "；".join(part for part in details if part)
    duration = int(item.get("duration_days", 1))
    end_day = None
    if item["date_rule"]["type"] == "sanfu":
        end_day = sanfu_periods(year, apple_entries)[item["date_rule"]["phase"]][1]
    elif duration > 1:
        end_day = day + timedelta(days=duration)
    if duration < 1:
        raise ValueError(f"Invalid event duration for {item['title']}")
    return Event(
        day=day,
        title=item["title"],
        category=category,
        description=description,
        source=item["source"],
        end_day=end_day,
    )


def events_for_year(year: int, apple_entries: list[AppleEntry] | None = None) -> list[Event]:
    if apple_entries is None:
        source_path = DATA / "apple_cn_holidays.ics"
        apple_entries = read_apple_feed(source_path) if source_path.exists() else []
    apple_titles = apple_titles_for_year(apple_entries, year)
    events: list[Event] = []
    for filename, category in (
        ("international_days.json", "国际纪念日"),
        ("cultural_days.json", "国际宗教与文化节日"),
        ("chinese_observances.json", "中国传统民俗与历法"),
    ):
        for item in json.loads((DATA / filename).read_text(encoding="utf-8")):
            if _canonical_title(item["title"]) in apple_titles:
                continue
            events.append(_make_supplement(item, year, category, apple_entries))

    unique = {(event.day, event.title): event for event in events}
    return sorted(unique.values(), key=lambda event: (event.day, event.title))


def ics_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def fold_line(line: str, limit: int = 75) -> str:
    chunks: list[str] = []
    current = ""
    for char in line:
        if len((current + char).encode("utf-8")) > limit:
            if current.endswith(" "):
                chunks.append(current[:-1])
                current = "  " + char
            else:
                chunks.append(current)
                current = " " + char
        else:
            current += char
    chunks.append(current)
    return "\r\n".join(chunks)


def build_ics(
    events: Iterable[Event],
    start_year: int,
    end_year: int,
    apple_entries: Iterable[AppleEntry] = (),
) -> str:
    events = list(events)
    if any(
        not event.title
        or any(char.isascii() and char.isalpha() for char in event.title)
        for event in events
    ):
        raise ValueError("Supplemental event titles must use Chinese names.")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Global Chinese Holidays//ZH-CN//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{ics_escape(CALENDAR_NAME)}",
        f"SOURCE;VALUE=URI:{APPLE_SOURCE_URL}",
        "X-WR-CALDESC:Apple 中国大陆日历及经审核的中国民俗、国际纪念日和文化节日。",
        "X-WR-TIMEZONE:Asia/Shanghai",
        "X-APPLE-LANGUAGE:zh",
        "X-APPLE-REGION:CN",
    ]
    for entry in apple_entries:
        lines.extend(entry.raw_lines)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for event in events:
        uid_seed = f"{event.day.isoformat()}|{event.title}".encode("utf-8")
        uid = hashlib.sha256(uid_seed).hexdigest()[:24] + "@global-chinese-holidays"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{event.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{(event.end_day or event.day + timedelta(days=1)):%Y%m%d}",
            f"SUMMARY:{ics_escape(event.title)}",
            f"CATEGORIES:{ics_escape(event.category)}",
            f"DESCRIPTION:{ics_escape(event.description)}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(
        line if line.startswith((" ", "\t")) else fold_line(line)
        for line in lines
    ) + "\r\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-year", type=int, default=date.today().year - 1)
    parser.add_argument("--years-ahead", type=int, default=11)
    parser.add_argument("--output", type=Path, default=OUT / "global.ics")
    parser.add_argument(
        "--apple-ics", type=Path, default=DATA / "apple_cn_holidays.ics"
    )
    args = parser.parse_args()

    apple_entries = read_apple_feed(args.apple_ics)
    end_year = args.start_year + args.years_ahead
    events = [
        event
        for year in range(args.start_year, end_year + 1)
        for event in events_for_year(year, apple_entries)
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        build_ics(events, args.start_year, end_year, apple_entries),
        encoding="utf-8",
        newline="",
    )

    manifest = {
        "calendar_name": CALENDAR_NAME,
        "subscription_url": SUBSCRIPTION_URL,
        "generated_at": date.today().isoformat(),
        "start_year": args.start_year,
        "end_year": end_year,
        "apple_source": APPLE_SOURCE_URL,
        "apple_source_vevent_count": len(apple_entries),
        "apple_source_sha256": hashlib.sha256(args.apple_ics.read_bytes()).hexdigest(),
        "supplement_event_count": len(events),
        "event_count": len(apple_entries) + len(events),
        "title_language": "zh-CN",
        "supplements": {
            "un_observances": len(json.loads(
                (DATA / "international_days.json").read_text(encoding="utf-8")
            )),
            "religious_cultural_observances": len(json.loads(
                (DATA / "cultural_days.json").read_text(encoding="utf-8")
            )),
            "chinese_observances": len(json.loads(
                (DATA / "chinese_observances.json").read_text(encoding="utf-8")
            )),
        },
        "notes": [
            "Apple VEVENT properties are retained without recomputing their dates.",
            "Supplemental events are filtered against Apple's titles to avoid duplicates.",
            "Estimated Islamic and Diwali dates can differ from local religious announcements.",
            "Chinese lunar dates use lunardate; solar terms prefer Apple's dates and use an approximation only when absent.",
        ],
    }
    (args.output.parent / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Generated {len(apple_entries)} Apple events and {len(events)} "
        f"supplements: {args.output} ({args.start_year}-{end_year})"
    )


if __name__ == "__main__":
    main()
