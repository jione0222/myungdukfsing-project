"""시간 계산 도구: '공부 날짜' 구하기, 날짜별로 나누기, 시간 글자로 바꾸기.

시간은 모두 '유닉스 시각'(1970년부터 지난 초, float)으로 다루고,
화면에 보이거나 날짜를 정할 때만 한국 시간으로 바꾼다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
WEEKDAYS = "월화수목금토일"


def study_date(ts: float, day_start_min: int) -> date:
    """이 시각의 공부가 어느 날짜에 들어가는지.

    하루가 새벽 4시(240분)에 시작하면, 새벽 2시 공부는 '어제' 날짜가 된다.
    """
    local = datetime.fromtimestamp(ts, KST)
    return (local - timedelta(minutes=day_start_min)).date()


def day_start_ts(d: date, day_start_min: int) -> float:
    """공부 날짜 d가 시작되는 시각(유닉스 시각)."""
    midnight = datetime(d.year, d.month, d.day, tzinfo=KST)
    return (midnight + timedelta(minutes=day_start_min)).timestamp()


def split_by_day(start: float, end: float, day_start_min: int) -> list[tuple[date, float, float]]:
    """start~end 공부를 하루 경계에서 잘라 (날짜, 시작, 끝) 목록으로 만든다."""
    pieces = []
    while start < end:
        d = study_date(start, day_start_min)
        boundary = day_start_ts(d + timedelta(days=1), day_start_min)
        piece_end = min(end, boundary)
        pieces.append((d, start, piece_end))
        start = piece_end
    return pieces


def week_start(d: date) -> date:
    """d가 들어 있는 주의 월요일."""
    return d - timedelta(days=d.weekday())


def month_start(d: date) -> date:
    return d.replace(day=1)


def format_duration(seconds: float) -> str:
    """초를 '3시간 5분'처럼 바꾼다. 1분이 안 되면 '45초'."""
    if 1 <= seconds < 60:
        return f"{int(seconds)}초"
    minutes = int(seconds // 60)
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours}시간 {minutes}분"
    if hours:
        return f"{hours}시간"
    return f"{minutes}분"


def format_clock(day_start_min: int) -> str:
    """240 → '오전 4:00'."""
    h, m = divmod(day_start_min, 60)
    ampm = "오전" if h < 12 else "오후"
    h12 = h % 12 or 12
    return f"{ampm} {h12}:{m:02d}"
