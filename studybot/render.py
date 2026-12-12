"""통계를 디스코드에 보일 글자로 만든다(그림 파일 없이 글자 막대그래프)."""

from __future__ import annotations

from datetime import date, timedelta

from .timeutil import WEEKDAYS, format_duration

BAR_WIDTH = 12
CAM_BLOCK = "█"
NORMAL_BLOCK = "▒"

KIND_LABEL = {"cam": "캠 공부", "normal": "일반 공부", None: "전체"}
MEDALS = ["🥇", "🥈", "🥉"]


def summary_lines(totals: dict[str, float]) -> str:
    cam, normal = totals["cam"], totals["normal"]
    return (
        f"📷 캠 공부: **{format_duration(cam)}**\n"
        f"📖 일반 공부: **{format_duration(normal)}**\n"
        f"⏱️ 합계: **{format_duration(cam + normal)}**"
    )


def week_chart(monday: date, days: dict[date, dict[str, float]], today: date) -> str:
    """월~일 막대그래프. █ 캠, ▒ 일반. 코드 블록 안에 넣어 칸을 맞춘다."""
    week = [monday + timedelta(days=i) for i in range(7)]
    totals = [days.get(d, {"cam": 0, "normal": 0}) for d in week]
    biggest = max((t["cam"] + t["normal"] for t in totals), default=0)
    lines = []
    for d, t in zip(week, totals):
        total = t["cam"] + t["normal"]
        if biggest > 0 and total > 0:
            cam_len = round(BAR_WIDTH * t["cam"] / biggest)
            normal_len = round(BAR_WIDTH * total / biggest) - cam_len
            # 아주 조금이라도 했으면 한 칸은 보이게
            if cam_len + normal_len == 0:
                if t["cam"] >= t["normal"]:
                    cam_len = 1
                else:
                    normal_len = 1
        else:
            cam_len = normal_len = 0
        bar = CAM_BLOCK * cam_len + NORMAL_BLOCK * normal_len
        bar = bar.ljust(BAR_WIDTH, " ")
        mark = "◀" if d == today else " "
        time_text = format_duration(total) if total >= 60 else "-"
        lines.append(f"{WEEKDAYS[d.weekday()]} {bar} {time_text} {mark}".rstrip())
    legend = f"{CAM_BLOCK} 캠  {NORMAL_BLOCK} 일반"
    return "```\n" + "\n".join(lines) + "\n```\n" + legend


def ranking_lines(rows: list[tuple[str, float]], start_rank: int = 1) -> str:
    """rows: (이름, 초)."""
    lines = []
    for i, (name, seconds) in enumerate(rows, start=start_rank):
        badge = MEDALS[i - 1] if i <= 3 else f"`{i:>2}.`"
        lines.append(f"{badge} {name} — **{format_duration(seconds)}**")
    return "\n".join(lines)
