#!/usr/bin/env python3
"""Refresh national and regional public holidays from the Nager.Date API."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "data" / "public_holidays.json"
DEFAULT_CHANGE_REPORT = ROOT / "docs" / "changes.json"
DEFAULT_BASE_URL = "https://date.nager.at/api/v3"
USER_AGENT = "global-chinese-holidays/1.0 (+https://github.com/valley0521/global-chinese-holidays)"


def fetch_json(url: str):
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                if response.status != 200:
                    raise RuntimeError(
                        f"Unexpected HTTP status {response.status} for {url}"
                    )
                return json.load(response)
        except HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 3:
                raise
            delay = exc.headers.get("Retry-After")
            time.sleep(min(float(delay) if delay else 2 ** attempt, 30))
        except URLError:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Unable to fetch {url}")


def fetch_country_year(base_url: str, year: int, country_code: str) -> list[dict]:
    url = f"{base_url}/PublicHolidays/{year}/{country_code}"
    holidays = fetch_json(url)
    if not isinstance(holidays, list):
        raise ValueError(f"Expected a list of holidays from {url}")

    validated = []
    for holiday in holidays:
        if not isinstance(holiday, dict):
            raise ValueError(f"Invalid holiday record from {url}")
        required = {"date", "localName", "name", "countryCode", "types"}
        if not required.issubset(holiday):
            raise ValueError(f"Holiday record is missing fields from {url}")
        if holiday["countryCode"] != country_code:
            raise ValueError(f"Country code mismatch in response from {url}")
        if date.fromisoformat(holiday["date"]).year != year:
            raise ValueError(f"Holiday date is outside the requested year in {url}")
        if not isinstance(holiday["types"], list):
            raise ValueError(f"Invalid holiday types in response from {url}")
        if not all(isinstance(holiday[key], str) and holiday[key].strip()
                   for key in ("localName", "name")):
            raise ValueError(f"Holiday names are empty or invalid in {url}")
        counties = holiday.get("counties")
        if counties is not None and (
            not isinstance(counties, list)
            or not all(isinstance(county, str) and county for county in counties)
        ):
            raise ValueError(f"Invalid holiday regions in {url}")
        if "Public" not in holiday["types"]:
            continue
        validated.append({
            "date": holiday["date"],
            "countryCode": country_code,
            "localName": holiday["localName"],
            "name": holiday["name"],
            "counties": counties or [],
            "types": holiday["types"],
        })
    return validated


def refresh(base_url: str, years: list[int]) -> dict:
    countries = fetch_json(f"{base_url}/AvailableCountries")
    if not isinstance(countries, list) or not countries:
        raise ValueError("Nager.Date returned no supported countries")

    country_codes = set()
    for country in countries:
        if not isinstance(country, dict) or not {
            "countryCode", "name"
        }.issubset(country):
            raise ValueError("Nager.Date returned an invalid country record")
        code = country["countryCode"]
        if not isinstance(code, str) or len(code) != 2 or code in country_codes:
            raise ValueError(f"Invalid or duplicate country code: {code!r}")
        country_codes.add(code)

    country_names = json.loads(
        (ROOT / "data" / "country_names_zh.json").read_text(encoding="utf-8")
    )
    missing = sorted(country_codes - country_names.keys())
    if missing:
        raise ValueError(
            "Add Simplified Chinese country names before publishing: "
            + ", ".join(missing)
        )

    records = []
    tasks = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        for year in years:
            for country_code in sorted(country_codes):
                tasks.append(executor.submit(
                    fetch_country_year, base_url, year, country_code
                ))
        for task in as_completed(tasks):
            records.extend(task.result())

    records.sort(key=lambda item: (
        item["date"], item["countryCode"], item["localName"]
    ))
    if not records:
        raise ValueError("Nager.Date returned no public holidays for the requested years")
    return {
        "schema_version": 1,
        "source": "https://date.nager.at/",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "years": years,
        "supported_countries": sorted(country_codes),
        "holidays": records,
    }


def build_change_report(previous: dict, current: dict) -> dict:
    def keyed(records: list[dict]) -> dict[str, dict]:
        return {
            json.dumps(record, ensure_ascii=False, sort_keys=True): record
            for record in records
        }

    old_records = keyed(previous.get("holidays", []))
    new_records = keyed(current["holidays"])
    added = [new_records[key] for key in sorted(new_records.keys() - old_records.keys())]
    removed = [old_records[key] for key in sorted(old_records.keys() - new_records.keys())]
    return {
        "generated_at": current["generated_at"],
        "source": current["source"],
        "previous_years": previous.get("years", []),
        "years": current["years"],
        "added_count": len(added),
        "removed_count": len(removed),
        "added": added,
        "removed": removed,
    }


def write_change_report(path: Path, report: dict) -> bool:
    if not (report["added_count"] or report["removed_count"]) and path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, action="append")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--changes-output", type=Path, default=DEFAULT_CHANGE_REPORT)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    args = parser.parse_args()
    now_year = datetime.now(timezone.utc).year
    years = sorted(set(args.year or [now_year, now_year + 1]))
    if any(year < 1901 or year > 2099 for year in years):
        parser.error("years must be between 1901 and 2099")

    previous = (
        json.loads(args.output.read_text(encoding="utf-8"))
        if args.output.exists()
        else {"years": [], "holidays": []}
    )
    data = refresh(args.base_url.rstrip("/"), years)
    report = build_change_report(previous, data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_change_report(args.changes_output, report)
    print(
        f"Synced {len(data['holidays'])} public holiday dates for "
        f"{len(data['supported_countries'])} countries and years "
        f"{', '.join(map(str, years))}; "
        f"{report['added_count']} added, {report['removed_count']} removed."
    )


if __name__ == "__main__":
    main()
