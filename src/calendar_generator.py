#!/usr/bin/env python3
"""Generate a Chinese-language international holiday calendar (RFC 5545 ICS)."""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

try:
    from lunardate import LunarDate
except ImportError:  # Allows non-lunar unit tests to run in offline environments.
    LunarDate = None

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs"
CALENDAR_NAME = "全球节日中文日历"
SUBSCRIPTION_URL = (
    "https://valley0521.github.io/global-chinese-holidays/global.ics"
)
MIN_LUNAR_YEAR = 1900
MAX_LUNAR_YEAR = 2099

@dataclass(frozen=True)
class Event:
    day: date
    title: str
    category: str
    description: str
    source: str


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        last = date(year + 1, 1, 1) - timedelta(days=1)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def easter_sunday(year: int) -> date:
    """Gregorian Easter, Meeus/Jones/Butcher algorithm."""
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


def lunar_date(year: int, month: int, day: int) -> date:
    if LunarDate is None:
        raise RuntimeError("Missing dependency. Run: pip install -r requirements.txt")
    try:
        return LunarDate(year, month, day).toSolarDate()
    except (ValueError, OverflowError) as exc:
        raise ValueError(
            f"Cannot convert lunar date {year}-{month}-{day}; "
            f"supported lunar years are {MIN_LUNAR_YEAR}-{MAX_LUNAR_YEAR}."
        ) from exc


def add(events: list[Event], day: date | None, title: str, category: str,
        description: str, source: str) -> None:
    if day is not None:
        events.append(Event(day, title, category, description, source))


def events_for_year(year: int) -> list[Event]:
    if not MIN_LUNAR_YEAR + 1 <= year <= MAX_LUNAR_YEAR:
        raise ValueError(
            f"Calendar years must be between {MIN_LUNAR_YEAR + 1} and "
            f"{MAX_LUNAR_YEAR} for complete lunar-date coverage."
        )

    events: list[Event] = []
    curated = "项目内置节日规则（正式发布前逐项补充权威来源）"
    # Broadly recognized international / cultural observances.
    fixed = [
        (1, 1, "元旦", "国际节日", "公历新年第一天。"),
        (2, 14, "情人节", "文化纪念日", "广泛流行的情感与文化纪念日。"),
        (3, 8, "国际妇女节", "国际纪念日", "联合国及全球广泛纪念的国际日。"),
        (4, 1, "愚人节", "文化纪念日", "流行文化纪念日，非公共假日。"),
        (4, 22, "世界地球日", "国际纪念日", "倡导环境保护的国际纪念日。"),
        (5, 1, "国际劳动节", "国际节日", "多个国家和地区的公共假日或纪念日。"),
        (6, 5, "世界环境日", "国际纪念日", "联合国环境规划署发起的国际纪念日。"),
        (10, 31, "万圣节", "文化节日", "源自西方传统、现已广泛流行的文化节日。"),
        (12, 24, "平安夜", "文化节日", "圣诞节前夜。"),
        (12, 25, "圣诞节", "宗教与文化节日", "基督宗教节日，也是全球广泛传播的文化节日。"),
        (12, 26, "节礼日", "地区节日", "英国及部分英联邦国家和地区的节日。"),
    ]
    for month, day, title, category, desc in fixed:
        add(events, date(year, month, day), title, category, desc, curated)

    # Commonly used dates for Mother's/Father's Day and US Thanksgiving.
    add(events, nth_weekday(year, 5, 6, 2), "母亲节", "文化纪念日",
        "按美国及许多国家采用的五月第二个星期日规则；各地日期可能不同。", curated)
    add(events, nth_weekday(year, 6, 6, 3), "父亲节", "文化纪念日",
        "按美国及许多国家采用的六月第三个星期日规则；各地日期可能不同。", curated)
    add(events, nth_weekday(year, 11, 3, 4), "美国感恩节", "国家节日",
        "美国感恩节，日期为十一月第四个星期四。", curated)

    easter = easter_sunday(year)
    add(events, easter - timedelta(days=2), "耶稣受难日", "宗教节日",
        "西方基督宗教传统中复活节前的星期五。", curated)
    add(events, easter, "复活节", "宗教与文化节日",
        "西方基督宗教复活节；日期按公历复活节算法计算。", curated)

    # Chinese lunar-calendar observances. These are observance dates, not
    # government-announced days off or make-up workdays.
    lunar_items = [
        (1, 1, "春节"), (1, 15, "元宵节"), (5, 5, "端午节"),
        (7, 7, "七夕节"), (7, 15, "中元节"), (8, 15, "中秋节"),
        (9, 9, "重阳节"), (12, 8, "腊八节"),
        (12, 23, "北方小年"), (12, 24, "南方小年"),
    ]
    lunar_descriptions = {
        "北方小年": "农历腊月二十三，常见于北方地区。",
        "南方小年": "农历腊月二十四，常见于南方地区。",
    }
    for lunar_year in (year - 1, year):
        for month, day, title in lunar_items:
            solar_day = lunar_date(lunar_year, month, day)
            if solar_day.year != year:
                continue
            description = lunar_descriptions.get(
                title, "按中国农历日期换算；不代表法定放假安排。"
            )
            add(events, solar_day, title, "中国传统节日", description, curated)

    # De-duplicate identical title/date pairs and return stable ordering.
    unique: dict[tuple[date, str], Event] = {}
    for event in events:
        unique[(event.day, event.title)] = event
    return sorted(unique.values(), key=lambda e: (e.day, e.title))


def ics_escape(value: str) -> str:
    return (value.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def fold_line(line: str, limit: int = 75) -> str:
    """Fold UTF-8 lines without splitting a multibyte character."""
    chunks: list[str] = []
    current = ""
    for char in line:
        candidate = current + char
        if len(candidate.encode("utf-8")) > limit:
            chunks.append(current)
            current = " " + char
        else:
            current = candidate
    chunks.append(current)
    return "\r\n".join(chunks)


def build_ics(events: Iterable[Event], start_year: int, end_year: int) -> str:
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Global Chinese Holidays//ZH-CN//EN",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{ics_escape(CALENDAR_NAME)}",
        f"SOURCE;VALUE=URI:{SUBSCRIPTION_URL}",
        "X-WR-CALDESC:精选国际节日与中国传统节日；不包含未经公告确认的中国法定调休安排。",
        "X-WR-TIMEZONE:Asia/Shanghai",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for event in events:
        uid_seed = f"{event.day.isoformat()}|{event.title}".encode("utf-8")
        uid = hashlib.sha256(uid_seed).hexdigest()[:24] + "@global-chinese-holidays"
        lines.extend([
            "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{event.day:%Y%m%d}",
            f"DTEND;VALUE=DATE:{event.day + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{ics_escape(event.title)}",
            f"CATEGORIES:{ics_escape(event.category)}",
            f"DESCRIPTION:{ics_escape(event.description)}；来源：{ics_escape(event.source)}",
            "TRANSP:TRANSPARENT", "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold_line(line) for line in lines) + "\r\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-year", type=int, default=date.today().year - 1)
    parser.add_argument("--years-ahead", type=int, default=11)
    parser.add_argument("--output", type=Path, default=OUT / "global.ics")
    args = parser.parse_args()
    end_year = args.start_year + args.years_ahead
    all_events = [event for year in range(args.start_year, end_year + 1)
                  for event in events_for_year(year)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(build_ics(all_events, args.start_year, end_year), encoding="utf-8", newline="")
    manifest = {
        "calendar_name": CALENDAR_NAME,
        "subscription_url": SUBSCRIPTION_URL,
        "generated_at": date.today().isoformat(),
        "start_year": args.start_year,
        "end_year": end_year,
        "event_count": len(all_events),
        "title_language": "zh-CN",
        "note": "Chinese statutory holiday schedules and make-up workdays are excluded unless officially announced and separately verified.",
    }
    (args.output.parent / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(all_events)} events: {args.output} ({args.start_year}-{end_year})")

if __name__ == "__main__":
    main()
