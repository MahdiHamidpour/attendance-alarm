"""Jalali dates, Persian digits and extracting today's first entry."""
from __future__ import annotations

import datetime as dt
import re

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def to_ascii_digits(s: str) -> str:
    return s.translate(_DIGITS)


def to_fa_digits(s: str) -> str:
    return str(s).translate(_FA)


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
            + (gy2 + 399) // 400 + gd + g_d_m[gm - 1])
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def today_jalali(today: dt.date | None = None) -> tuple[int, int, int]:
    today = today or dt.date.today()
    return gregorian_to_jalali(today.year, today.month, today.day)


_DATE_RE = re.compile(r"(\d{4})\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})")
_TIME_RE = re.compile(r"(\d{1,2})\s*:\s*(\d{2})")


def parse_jalali_date(s: str) -> tuple[int, int, int] | None:
    m = _DATE_RE.search(to_ascii_digits(s or ""))
    return tuple(int(x) for x in m.groups()) if m else None  # type: ignore[return-value]


def parse_time(s: str) -> dt.time | None:
    m = _TIME_RE.search(to_ascii_digits(s or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return dt.time(h, mi)


def find_first_entry(rows: list[list[str]], today_j: tuple[int, int, int]) -> dt.time | None:
    """rows: cell texts of the 'interval-io' table.

    Columns: start date, weekday, start time, end time, end date, presence.
    Returns the earliest start time among today's rows.
    """
    times = []
    for cells in rows:
        if len(cells) < 3:
            continue
        if parse_jalali_date(cells[0]) != today_j:
            continue
        t = parse_time(cells[2])
        if t:
            times.append(t)
    return min(times) if times else None
