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
        "世界粮食日": "世界粮食日",
        "春節": "春节",
        "农历新年": "春节",
        "中国新年": "春节",
        "中国春节": "春节",
        "元旦节": "元旦",
        "中秋": "中秋节",
        "端午": "端午节",
        "清明": "清明节",
    }
    return aliases.get(title.strip(), title.strip())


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


def _date_from_rule(rule: dict, year: int) -> date:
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
    raise ValueError(f"Unsupported observance date rule: {rule_type!r}")


def _make_supplement(item: dict, year: int, category: str) -> Event:
    day = _date_from_rule(item["date_rule"], year)
    details = [
        f"官方名称：{item['official_name']}",
        f"设立或传承机构：{item['establishing_body']}",
        f"地区：{item['region']}" if "region" in item else "",
        item["date_note"],
        f"来源：{item['source']}",
    ]
    description = "；".join(part for part in details if part)
    duration = int(item.get("duration_days", 1))
    if duration < 1:
        raise ValueError(f"Invalid event duration for {item['title']}")
    return Event(
        day=day,
        title=item["title"],
        category=category,
        description=description,
        source=item["source"],
        end_day=day + timedelta(days=duration) if duration > 1 else None,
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
    ):
        for item in json.loads((DATA / filename).read_text(encoding="utf-8")):
            if _canonical_title(item["title"]) in apple_titles:
                continue
            events.append(_make_supplement(item, year, category))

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
        "X-WR-CALDESC:Apple 中国大陆节日日历及经审核的国际纪念日与文化节日。",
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
        },
        "notes": [
            "Apple VEVENT properties are retained without recomputing their dates.",
            "Supplemental events are filtered against Apple's titles to avoid duplicates.",
            "Estimated Islamic and Diwali dates can differ from local religious announcements.",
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
