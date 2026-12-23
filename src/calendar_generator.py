#!/usr/bin/env python3
"""Generate a Chinese-language international holiday calendar (RFC 5545 ICS)."""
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
from urllib.parse import urlparse

try:
    from lunardate import LunarDate
except ImportError:  # Allows non-lunar unit tests to run in offline environments.
    LunarDate = None

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs"
DATA = ROOT / "data"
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
    end_day: date | None = None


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


def _sun_ecliptic_longitude(jd: float) -> float:
    days = jd - 2451545.0
    mean_longitude = (280.46646 + 0.9856474 * days) % 360.0
    mean_anomaly = math.radians((357.52911 + 0.98560028 * days) % 360.0)
    equation = (
        (1.914602 - 0.004817 * days / 36525.0 - 0.000014 * (days / 36525.0) ** 2)
        * math.sin(mean_anomaly)
        + (0.019993 - 0.000101 * (days / 36525.0)) * math.sin(2 * mean_anomaly)
        + 0.000289 * math.sin(3 * mean_anomaly)
    )
    apparent_longitude = (
        mean_longitude + equation - 0.00569
        - 0.00478 * math.sin(math.radians(125.04 - 0.052954 * days))
    ) % 360.0
    return apparent_longitude


def _jd_at_gregorian(day: date) -> float:
    dt = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
    return dt.timestamp() / 86400.0 + 2440587.5


def _jd_to_gregorian(jd: float) -> date:
    timestamp = (jd - 2440587.5) * 86400.0
    return datetime.fromtimestamp(timestamp, timezone.utc).date()


def solar_term_dates(year: int) -> dict[int, date]:
    """Approximate the 24 traditional solar terms by apparent solar longitude."""
    start = date(year - 1, 12, 1)
    end = date(year + 1, 1, 31)
    start_jd = _jd_at_gregorian(start)
    end_jd = _jd_at_gregorian(end)
    longitude_targets = {n * 15: n for n in range(24)}
    found: dict[int, date] = {}

    for target_index in range(24):
        target = target_index * 15
        previous_jd = start_jd
        previous_longitude = _sun_ecliptic_longitude(previous_jd)
        for step in range(1, int(end_jd - start_jd) + 1):
            current_jd = start_jd + step
            current_longitude = _sun_ecliptic_longitude(current_jd)
            previous_phase = (previous_longitude - target) % 360.0
            current_phase = (current_longitude - target) % 360.0
            if previous_phase > 180.0 and current_phase < 180.0:
                low, high = previous_jd, current_jd
                for _ in range(30):
                    middle = (low + high) / 2.0
                    middle_phase = (_sun_ecliptic_longitude(middle) - target) % 360.0
                    if middle_phase > 180.0:
                        low = middle
                    else:
                        high = middle
                day = _jd_to_gregorian((low + high) / 2.0)
                if day.year == year:
                    found[target_index] = day
                    break
            previous_jd = current_jd
            previous_longitude = current_longitude
    return found


def add(events: list[Event], day: date | None, title: str, category: str,
        description: str, source: str) -> None:
    if day is not None:
        events.append(Event(day, title, category, description, source))


def load_json(path: Path) -> dict | list:
    return json.loads(path.read_text(encoding="utf-8"))


def _unescape_ics_text(value: str) -> str:
    return re.sub(
        r"\\([\\,;nN])",
        lambda match: {
            "\\": "\\",
            ",": ",",
            ";": ";",
            "n": "\n",
            "N": "\n",
        }[match.group(1)],
        value,
    )


def _canonical_title(title: str) -> str:
    aliases = {
        "中国新年": "春节",
        "中国春节": "春节",
        "农历新年": "春节",
        "春節": "春节",
        "元旦节": "元旦",
        "中秋": "中秋节",
        "端午": "端午节",
        "清明": "清明节",
    }
    return aliases.get(title.strip(), title.strip())


def _annual_occurrence(start: date, rule: str, target_year: int) -> date | None:
    parts = {}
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


def apple_calendar_events(year: int) -> list[Event]:
    """Parse Apple's Chinese holiday ICS; events here override same-title rules."""
    path = DATA / "apple_cn_holidays.ics"
    if not path.exists():
        return []

    physical_lines = path.read_text(encoding="utf-8-sig").splitlines()
    lines: list[str] = []
    for line in physical_lines:
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)

    events: list[Event] = []
    current: dict[str, str] | None = None
    for line in lines:
        if line == "BEGIN:VEVENT":
            current = {}
            continue
        if line == "END:VEVENT":
            if current is None:
                continue
            summary = current.get("SUMMARY", "").strip()
            start_value = current.get("DTSTART", "")
            if summary and start_value:
                start = _ics_date(start_value)
                end = (
                    _ics_date(current["DTEND"])
                    if current.get("DTEND")
                    else start + timedelta(days=1)
                )
                if end <= start:
                    raise ValueError(f"Apple holiday event has invalid end date: {summary}")
                if current.get("RRULE"):
                    occurrence = _annual_occurrence(
                        start, current["RRULE"], year
                    )
                else:
                    occurrence = start if start.year == year else None
                if occurrence is not None:
                    events.append(Event(
                        day=occurrence,
                        title=summary,
                        category="Apple 官方中国日历",
                        description="日期以 Apple 中国节日日历为准。",
                        source="https://calendars.icloud.com/holidays/cn_zh.ics",
                        end_day=occurrence + (end - start),
                    ))
            current = None
            continue
        if current is None or ":" not in line:
            continue
        property_name, value = line.split(":", 1)
        name = property_name.split(";", 1)[0].upper()
        if name in {"SUMMARY", "DTSTART", "DTEND", "RRULE"}:
            current[name] = _unescape_ics_text(value)
    return events


def _ics_date(value: str) -> date:
    value = value.strip()
    if re.fullmatch(r"\d{8}", value):
        return datetime.strptime(value, "%Y%m%d").date()
    if re.fullmatch(r"\d{8}T\d{6}Z?", value):
        return datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S").date()
    raise ValueError(f"Unsupported Apple ICS date value: {value!r}")


def public_holiday_events(year: int) -> list[Event]:
    """Only China public-holiday records are retained in this merged feed."""
    return []


def china_official_events(year: int) -> list[Event]:
    calendar = load_json(DATA / "china_official_calendar.json")
    year_data = calendar.get("years", {}).get(str(year), {})
    if not year_data:
        return []
    notice_url = year_data.get("notice_url", "")
    notice_host = urlparse(notice_url).hostname or ""
    if not notice_url.startswith("https://") or not notice_host.endswith(".gov.cn"):
        raise ValueError(
            f"China calendar {year} must cite its official gov.cn notice."
        )

    events = []
    for item in year_data.get("holidays", []):
        day = date.fromisoformat(item["date"])
        if day.year != year or not item.get("title"):
            raise ValueError(f"Invalid China public holiday entry for {year}")
        events.append(Event(
            day, item["title"], "中国法定节假日",
            item.get("description", "国务院办公厅公布的放假安排。"),
            notice_url,
        ))
    for item in year_data.get("make_up_working_days", []):
        day = date.fromisoformat(item["date"])
        if day.year != year:
            raise ValueError(f"Invalid China make-up workday for {year}")
        events.append(Event(
            day, "调休上班", "中国调休工作日",
            item.get("description", "国务院办公厅公布的调休上班安排。"),
            notice_url,
        ))
    return events


def events_for_year(year: int) -> list[Event]:
    if not MIN_LUNAR_YEAR + 1 <= year <= MAX_LUNAR_YEAR:
        raise ValueError(
            f"Calendar years must be between {MIN_LUNAR_YEAR + 1} and "
            f"{MAX_LUNAR_YEAR} for complete lunar-date coverage."
        )

    apple_events = apple_calendar_events(year)
    apple_titles = {_canonical_title(event.title) for event in apple_events}
    events: list[Event] = list(apple_events)
    curated = "项目内置节日规则（正式发布前逐项补充权威来源）"
    # Broadly recognized international / cultural observances.
    fixed = [
        (1, 1, "元旦", "国际节日", "公历新年第一天。"),
        (4, 1, "愚人节", "文化纪念日", "流行文化纪念日，非公共假日。"),
        (5, 1, "国际劳动节", "国际节日", "多个国家和地区的公共假日或纪念日。"),
        (10, 31, "万圣节", "文化节日", "源自西方传统、现已广泛流行的文化节日。"),
        (12, 24, "平安夜", "文化节日", "圣诞节前夜。"),
        (12, 25, "圣诞节", "宗教与文化节日", "基督宗教节日，也是全球广泛传播的文化节日。"),
    ]
    for month, day, title, category, desc in fixed:
        if _canonical_title(title) not in apple_titles:
            add(events, date(year, month, day), title, category, desc, curated)

    if _canonical_title("美国母亲节") not in apple_titles:
        add(events, nth_weekday(year, 5, 6, 2), "美国母亲节", "美国文化纪念日",
            "美国母亲节，日期为五月第二个星期日；其他国家和地区日期可能不同。", "美国通行规则")
    if _canonical_title("美国父亲节") not in apple_titles:
        add(events, nth_weekday(year, 6, 6, 3), "美国父亲节", "美国文化纪念日",
            "美国父亲节，日期为六月第三个星期日；其他国家和地区日期可能不同。", "美国通行规则")
    if _canonical_title("美国感恩节") not in apple_titles:
        add(events, nth_weekday(year, 11, 3, 4), "美国感恩节", "国家节日",
            "美国感恩节，日期为十一月第四个星期四。", curated)

    easter = easter_sunday(year)
    if _canonical_title("耶稣受难日") not in apple_titles:
        add(events, easter - timedelta(days=2), "耶稣受难日", "宗教节日",
            "西方基督宗教传统中复活节前的星期五。", curated)
    if _canonical_title("复活节") not in apple_titles:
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
            if _canonical_title(title) in apple_titles:
                continue
            description = lunar_descriptions.get(
                title, "按中国农历日期换算；不代表法定放假安排。"
            )
            add(events, solar_day, title, "中国传统节日", description, curated)

    term_names = {
        315: "立春", 330: "雨水", 345: "惊蛰",
        0: "春分", 15: "清明", 30: "谷雨",
        45: "立夏", 60: "小满", 75: "芒种",
        90: "夏至", 105: "小暑", 120: "大暑",
        135: "立秋", 150: "处暑", 165: "白露",
        180: "秋分", 195: "寒露", 210: "霜降",
        225: "立冬", 240: "小雪", 255: "大雪",
        270: "冬至", 285: "小寒", 300: "大寒",
    }
    for index, day in solar_term_dates(year).items():
        title = term_names[index * 15]
        if _canonical_title(title) in apple_titles:
            continue
        add(
            events, day, title, "二十四节气",
            "按太阳黄经节气点换算；远期日期可能与官方转换表有一天级差异。",
            "太阳黄经历法换算",
        )

    for item in load_json(DATA / "international_days.json"):
        if _canonical_title(item["title"]) in apple_titles:
            continue
        if "day" in item:
            day = date(year, item["month"], item["day"])
        else:
            day = nth_weekday(
                year, item["month"], item["weekday"], item["occurrence"]
            )
        add(
            events, day, item["title"], "联合国及国际机构纪念日",
            "联合国或国际机构设立的国际纪念日。", item["source"],
        )

    for event in china_official_events(year):
        if _canonical_title(event.title) not in apple_titles:
            events.append(event)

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
    events = list(events)
    if any(
        not event.title
        or any(char.isascii() and char.isalpha() for char in event.title)
        for event in events
    ):
        raise ValueError("Calendar event titles must be non-empty and use Chinese names.")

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
            f"DTEND;VALUE=DATE:{(event.end_day or event.day + timedelta(days=1)):%Y%m%d}",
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
        "apple_source_event_count": sum(
            event.source == "https://calendars.icloud.com/holidays/cn_zh.ics"
            for event in all_events
        ),
        "apple_source_sha256": (
            hashlib.sha256((DATA / "apple_cn_holidays.ics").read_bytes()).hexdigest()
            if (DATA / "apple_cn_holidays.ics").exists()
            else None
        ),
        "sources": {
            "apple_china_calendar": (
                "https://calendars.icloud.com/holidays/cn_zh.ics; "
                "matching titles use Apple's DTSTART and DTEND"
            ),
            "international_days": "Curated United Nations and agency observances",
            "china_statutory_holidays": "Manually reviewed State Council notices",
            "chinese_lunar_dates": "lunardate 0.2.2 lookup table; selected dates regression-tested",
            "solar_terms": (
                "Apple dates where present; apparent-solar-longitude fallback "
                "for terms not listed in the source"
            ),
        },
        "china_official_years": sorted(
            load_json(DATA / "china_official_calendar.json")
            .get("years", {}).keys()
        ),
        "note": "Global holiday data is limited to the countries and dates published by its named sources; observances and local rules may be incomplete.",
    }
    (args.output.parent / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Generated {len(all_events)} events: {args.output} ({args.start_year}-{end_year})")

if __name__ == "__main__":
    main()
