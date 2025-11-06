#!/usr/bin/env python3
"""基于国务院公告自动生成2026年放假与调休日历的工具。"""

from __future__ import annotations

import argparse
import csv
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

import requests
from bs4 import BeautifulSoup


HOLIDAY_PARAGRAPH_PATTERN = re.compile(r"^[一二三四五六七]、(.+?)：")


@dataclass(frozen=True)
class HolidayInfo:
    holiday: str
    sentence: str


def fetch_paragraphs(url: str) -> List[str]:
    """抓取网页正文段落。"""

    response = requests.get(url, timeout=15)
    response.raise_for_status()

    # 国务院网站页面编码为 UTF-8，但显式设置更安全
    response.encoding = "utf-8"

    soup = BeautifulSoup(response.text, "html.parser")
    container = soup.find("div", class_="trs_editor_view")
    if not container:
        raise RuntimeError("未找到正文容器，网页结构可能已更新")

    paragraphs: List[str] = []
    for p in container.find_all("p"):
        text = p.get_text(strip=True)
        if text:
            paragraphs.append(text)
    return paragraphs


def _remove_parentheses(text: str) -> str:
    """移除句子中的括号内容，简化日期解析。"""

    return re.sub(r"（[^（）]*）", "", text)


def parse_holiday_data(paragraphs: Iterable[str], year: int) -> Tuple[Dict[date, HolidayInfo], Dict[date, HolidayInfo]]:
    """解析段落，返回放假日期与补班日期。"""

    rest_days: Dict[date, HolidayInfo] = {}
    work_days: Dict[date, HolidayInfo] = {}

    current_holiday: str | None = None

    for raw_text in paragraphs:
        match = HOLIDAY_PARAGRAPH_PATTERN.match(raw_text)
        if not match:
            continue

        current_holiday = match.group(1).strip()
        content = raw_text.split("：", 1)[1]

        sentences = [s for s in re.split(r"[。；]", content) if s.strip()]
        for sentence in sentences:
            normalized = sentence.strip()
            if not normalized:
                continue

            if "上班" in normalized:
                dates = _parse_date_list(normalized.split("上班", 1)[0], year)
                for dt in dates:
                    work_days[dt] = HolidayInfo(current_holiday, normalized + "。")
            if "放假" in normalized:
                for dt in _parse_date_range(normalized, year):
                    rest_days[dt] = HolidayInfo(current_holiday, normalized + "。")

    if not rest_days:
        raise RuntimeError("未解析到放假日期，请检查页面内容是否发生变化")

    return rest_days, work_days


def _parse_date_range(sentence: str, year: int) -> List[date]:
    """解析“X月Y日至…日放假”形式的日期范围。"""

    text = _remove_parentheses(sentence)

    # 提取开始日期
    start_match = re.search(r"(\d+)月(\d+)日", text)
    if not start_match:
        raise ValueError(f"无法从句子中解析开始日期：{sentence}")

    start_month = int(start_match.group(1))
    start_day = int(start_match.group(2))
    start_date = date(year, start_month, start_day)

    # 提取结束日期
    if "至" in text:
        span_text = text.split("至", 1)[1]
        end_match = re.search(r"(\d+)月(\d+)日", span_text)
        if end_match:
            end_month = int(end_match.group(1))
            end_day = int(end_match.group(2))
        else:
            end_day_match = re.search(r"(\d+)日", span_text)
            if not end_day_match:
                raise ValueError(f"无法从句子中解析结束日期：{sentence}")
            end_month = start_month
            end_day = int(end_day_match.group(1))
    else:
        end_month = start_month
        end_day = start_day

    end_date = date(year, end_month, end_day)
    if end_date < start_date:
        raise ValueError(f"解析到的结束日期早于开始日期：{sentence}")

    days: List[date] = []
    cursor = start_date
    while cursor <= end_date:
        days.append(cursor)
        cursor += timedelta(days=1)

    return days


def _parse_date_list(fragment: str, year: int) -> List[date]:
    """解析“X月Y日、X月Z日”形式的日期列表。"""

    text = _remove_parentheses(fragment)
    parts = [p for p in text.split("、") if p.strip()]
    dates: List[date] = []
    last_month: int | None = None

    for part in parts:
        part = part.strip()
        match = re.search(r"(?:(\d+)月)?(\d+)日", part)
        if not match:
            raise ValueError(f"无法从片段中解析日期：{fragment}")

        month = int(match.group(1)) if match.group(1) else last_month
        if month is None:
            raise ValueError(f"缺少月份信息：{fragment}")
        last_month = month
        day = int(match.group(2))
        dates.append(date(year, month, day))

    return dates


def build_calendar(year: int, rest_days: Dict[date, HolidayInfo], work_days: Dict[date, HolidayInfo]) -> List[Dict[str, str]]:
    """生成全年日历记录。"""

    records: List[Dict[str, str]] = []
    current = date(year, 1, 1)
    end = date(year, 12, 31)

    while current <= end:
        is_weekend = current.weekday() >= 5
        natural_work = not is_weekend

        is_workday = natural_work
        note = ""

        if current in rest_days:
            is_workday = False
            note = rest_days[current].holiday
        if current in work_days:
            is_workday = True
            note = work_days[current].holiday

        needs_adjustment = is_workday != natural_work

        records.append(
            {
                "日期": current.strftime("%Y-%m-%d"),
                "是否是工作": "是" if is_workday else "否",
                "是否是休息日": "否" if is_workday else "是",
                "是否需要调休": "是" if needs_adjustment else "否",
            }
        )

        current += timedelta(days=1)

    return records


def write_csv(records: Iterable[Dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["日期", "是否是工作", "是否是休息日", "是否需要调休"]

    with path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames)
        writer.writeheader()
        for record in records:
            writer.writerow(record)


def _escape_ics_text(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(",", "\\,")
        .replace(";", "\\;")
        .replace("\n", "\\n")
    )


def build_ics_events(year: int, rest_days: Dict[date, HolidayInfo], work_days: Dict[date, HolidayInfo]) -> List[List[str]]:
    """根据调休信息构建ICS事件。"""

    events: List[List[str]] = []
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for day, info in sorted(rest_days.items()):
        if day.weekday() >= 5:
            # 周末本就休息，不需要标记
            continue

        summary = "休"
        description = f"{info.holiday}放假"
        events.append(
            _build_event_lines(
                day,
                summary=summary,
                description=description,
                uid_suffix=f"rest-{day.isoformat()}",
                dtstamp=dtstamp,
            )
        )

    for day, info in sorted(work_days.items()):
        if day.weekday() < 5:
            # 工作日原本就上班
            continue

        summary = "班"
        description = f"{info.holiday}调休补班"
        events.append(
            _build_event_lines(
                day,
                summary=summary,
                description=description,
                uid_suffix=f"work-{day.isoformat()}",
                dtstamp=dtstamp,
            )
        )

    return events


def _build_event_lines(day: date, summary: str, description: str, uid_suffix: str, dtstamp: str) -> List[str]:
    dtstart = day.strftime("%Y%m%d")
    dtend = (day + timedelta(days=1)).strftime("%Y%m%d")
    uid = f"{uid_suffix}@custom-calendar-2026"

    return [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART;VALUE=DATE:{dtstart}",
        f"DTEND;VALUE=DATE:{dtend}",
        f"SUMMARY:{_escape_ics_text(summary)}",
        f"DESCRIPTION:{_escape_ics_text(description)}",
        "TRANSP:TRANSPARENT",
        "END:VEVENT",
    ]


def write_ics(events: List[List[str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Custom Calendar//Holiday 2026//CN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:2026节假日调休提醒",
        "X-WR-TIMEZONE:Asia/Shanghai",
    ]

    for event_lines in events:
        lines.extend(event_lines)

    lines.append("END:VCALENDAR")

    content = "\r\n".join(lines) + "\r\n"
    path.write_text(content, encoding="utf-8")


def run_pipeline(url: str, year: int, csv_path: Path, ics_path: Path) -> None:
    paragraphs = fetch_paragraphs(url)
    rest_days, work_days = parse_holiday_data(paragraphs, year)

    records = build_calendar(year, rest_days, work_days)
    write_csv(records, csv_path)

    events = build_ics_events(year, rest_days, work_days)
    write_ics(events, ics_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="抓取国务院节假日安排并生成CSV与ICS文件"
    )
    parser.add_argument(
        "--year",
        type=int,
        default=2026,
        help="目标年份（默认：2026）",
    )
    parser.add_argument(
        "--url",
        default="https://www.gov.cn/zhengce/content/202511/content_7047090.htm",
        help="节假日安排公告的网址",
    )
    parser.add_argument(
        "--csv-path",
        type=Path,
        default=Path("output/holiday_schedule_2026.csv"),
        help="CSV 输出路径",
    )
    parser.add_argument(
        "--ics-path",
        type=Path,
        default=Path("output/holiday_schedule_2026.ics"),
        help="ICS 输出路径",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_pipeline(args.url, args.year, args.csv_path, args.ics_path)


if __name__ == "__main__":
    main()

