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
from lunardate import LunarDate


HOLIDAY_PARAGRAPH_PATTERN = re.compile(r"^[一二三四五六七]、(.+?)：")

HEAVENLY_STEMS = ["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
EARTHLY_BRANCHES = ["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
CHINESE_ZODIAC = ["鼠", "牛", "虎", "兔", "龙", "蛇", "马", "羊", "猴", "鸡", "狗", "猪"]
CHINESE_DIGITS = {"0": "〇", "1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六", "7": "七", "8": "八", "9": "九"}
LUNAR_MONTH_NAMES = [
    "正月",
    "二月",
    "三月",
    "四月",
    "五月",
    "六月",
    "七月",
    "八月",
    "九月",
    "十月",
    "冬月",
    "腊月",
]
LUNAR_DAY_NAMES = [
    "初一",
    "初二",
    "初三",
    "初四",
    "初五",
    "初六",
    "初七",
    "初八",
    "初九",
    "初十",
    "十一",
    "十二",
    "十三",
    "十四",
    "十五",
    "十六",
    "十七",
    "十八",
    "十九",
    "二十",
    "廿一",
    "廿二",
    "廿三",
    "廿四",
    "廿五",
    "廿六",
    "廿七",
    "廿八",
    "廿九",
    "三十",
]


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


def _is_lunar_leap_month(lunar: LunarDate) -> bool:
    value = getattr(lunar, "isleap", None)
    if value is None:
        value = getattr(lunar, "leap", False)
    if callable(value):
        value = value()
    return bool(value)


def _format_chinese_number(number: int) -> str:
    return "".join(CHINESE_DIGITS[digit] for digit in str(number))


def _format_ganzhi_year(year: int) -> str:
    return HEAVENLY_STEMS[(year - 4) % 10] + EARTHLY_BRANCHES[(year - 4) % 12]


def _format_lunar_month(lunar: LunarDate) -> str:
    base = LUNAR_MONTH_NAMES[lunar.month - 1]
    if _is_lunar_leap_month(lunar):
        return "闰" + base
    return base


def _format_lunar_day(day: int) -> str:
    if not 1 <= day <= 30:
        raise ValueError(f"无效的农历日期：{day}")
    return LUNAR_DAY_NAMES[day - 1]


def _format_lunar_summary(lunar: LunarDate) -> str:
    month_str = _format_lunar_month(lunar)
    if lunar.day == 1:
        return month_str
    return _format_lunar_day(lunar.day)


def _build_lunar_description(gregorian: date, lunar: LunarDate) -> str:
    ganzhi = _format_ganzhi_year(lunar.year)
    zodiac = CHINESE_ZODIAC[(lunar.year - 4) % 12]
    lunar_year_cn = _format_chinese_number(lunar.year)
    month_str = _format_lunar_month(lunar)
    day_str = _format_lunar_day(lunar.day)

    lines = [
        f"公历：{gregorian.isoformat()}",
        f"农历：{lunar_year_cn}年（{ganzhi}年，生肖{zodiac}）{month_str}{day_str}",
    ]
    return "\n".join(lines)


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
    uid_namespace = f"holiday-{year}"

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
                uid_namespace=uid_namespace,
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
                uid_namespace=uid_namespace,
            )
        )

    return events


def build_lunar_ics_events(start_year: int, end_year: int) -> List[List[str]]:
    if end_year < start_year:
        raise ValueError("结束年份必须大于或等于起始年份")

    events: List[List[str]] = []
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    uid_namespace = f"lunar-{start_year}-{end_year}"

    current = date(start_year, 1, 1)
    final_day = date(end_year, 12, 31)

    while current <= final_day:
        try:
            lunar = LunarDate.fromSolarDate(current.year, current.month, current.day)
        except ValueError as exc:
            raise ValueError(
                "农历换算失败：lunardate 仅支持 1900-2099 年之间的公历日期"
            ) from exc

        summary = _format_lunar_summary(lunar)
        description = _build_lunar_description(current, lunar)

        events.append(
            _build_event_lines(
                current,
                summary=summary,
                description=description,
                uid_suffix=f"lunar-{current.isoformat()}",
                dtstamp=dtstamp,
                uid_namespace=uid_namespace,
            )
        )

        current += timedelta(days=1)

    return events


def _build_event_lines(
    day: date,
    summary: str,
    description: str,
    uid_suffix: str,
    dtstamp: str,
    uid_namespace: str,
) -> List[str]:
    dtstart = day.strftime("%Y%m%d")
    dtend = (day + timedelta(days=1)).strftime("%Y%m%d")
    uid = f"{uid_suffix}@{uid_namespace}"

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


def write_ics(
    events: List[List[str]],
    path: Path,
    calendar_name: str,
    prod_id: str,
    method: str = "PUBLISH",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{_escape_ics_text(prod_id)}",
        "CALSCALE:GREGORIAN",
    ]

    if method:
        lines.append(f"METHOD:{_escape_ics_text(method)}")

    lines.extend(
        [
            f"X-WR-CALNAME:{_escape_ics_text(calendar_name)}",
        "X-WR-TIMEZONE:Asia/Shanghai",
        ]
    )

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
    calendar_name = f"{year}节假日调休提醒"
    prod_id = f"-//Custom Calendar//Holiday {year}//CN"
    write_ics(events, ics_path, calendar_name=calendar_name, prod_id=prod_id)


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
    parser.add_argument(
        "--lunar-start-year",
        type=int,
        help="生成农历日历的起始年份（可选）",
    )
    parser.add_argument(
        "--lunar-end-year",
        type=int,
        help="生成农历日历的结束年份（默认与起始年份相同）",
    )
    parser.add_argument(
        "--lunar-ics-path",
        type=Path,
        help="农历 ICS 输出路径（默认：output/lunar_calendar_{start}-{end}.ics）",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    run_pipeline(args.url, args.year, args.csv_path, args.ics_path)

    if args.lunar_start_year is not None:
        lunar_start = args.lunar_start_year
        lunar_end = args.lunar_end_year or lunar_start

        lunar_events = build_lunar_ics_events(lunar_start, lunar_end)

        if args.lunar_ics_path:
            lunar_path = args.lunar_ics_path
        else:
            if lunar_start == lunar_end:
                filename = f"lunar_calendar_{lunar_start}.ics"
            else:
                filename = f"lunar_calendar_{lunar_start}_{lunar_end}.ics"
            lunar_path = Path("output") / filename

        calendar_name = (
            f"{lunar_start}年农历日历"
            if lunar_start == lunar_end
            else f"{lunar_start}-{lunar_end}年农历日历"
        )
        prod_id = f"-//Custom Calendar//Chinese Lunar {lunar_start}-{lunar_end}//CN"

        write_ics(
            lunar_events,
            lunar_path,
            calendar_name=calendar_name,
            prod_id=prod_id,
        )


if __name__ == "__main__":
    main()

