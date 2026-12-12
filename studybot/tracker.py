"""공부 시간 측정의 핵심 규칙. 디스코드를 몰라도 되게 만들어서 따로 시험할 수 있다.

기록 종류 정하기:
- 채널 종류가 '측정 안 함'이거나 음성 채널 밖이면 → 측정 안 함
- '캠' 채널에서 캠을 켜고 있으면 → 캠 공부
- 그 밖(캠 채널에서 캠을 끈 경우 포함) → 일반 공부

채널을 옮기거나 캠을 켜고 끄면 지금까지의 기록을 닫고 새 기록을 시작한다.
한 기록이 1분이 안 되면 버린다. 하루 경계를 넘으면 날짜별로 나눠 저장한다.
"""

from __future__ import annotations

import time
from collections import defaultdict
from datetime import date
from typing import Callable, Iterable

from .db import Active, Storage
from .timeutil import split_by_day, study_date

MIN_SECONDS = 60

# user_id → 날짜 → {'cam': 초, 'normal': 초}
Usage = dict[int, dict[date, dict[str, float]]]


class Tracker:
    def __init__(self, db: Storage, clock: Callable[[], float] = time.time):
        self.db = db
        self.clock = clock

    # ---------- 종류 정하기 ----------
    def kind_for(self, guild_id: int, channel_id: int | None, self_video: bool) -> str | None:
        if channel_id is None:
            return None
        channel_kind = self.db.channel_kind(guild_id, channel_id) or "normal"
        if channel_kind == "none":
            return None
        if channel_kind == "cam" and self_video:
            return "cam"
        return "normal"

    # ---------- 상태 바뀜 ----------
    def update(self, guild_id: int, user_id: int, channel_id: int | None, kind: str | None,
               now: float | None = None) -> None:
        """한 사람의 지금 상태(채널, 종류)를 알려 주면 기록을 이어 가거나 바꾼다."""
        now = self.clock() if now is None else now
        current = self.db.get_active(guild_id, user_id)
        if current and kind and current.kind == kind and current.channel_id == channel_id:
            return  # 그대로 공부 중(마이크를 끄는 것처럼 상관없는 변화)
        if current:
            self._finish(current, now)
        if kind and channel_id is not None:
            self.db.start_active(Active(guild_id, user_id, channel_id, kind, now, now))

    def _finish(self, a: Active, end: float) -> None:
        self.db.remove_active(a.guild_id, a.user_id)
        if end - a.started_at < MIN_SECONDS:
            return
        day_start = self.db.day_start_min(a.guild_id)
        self.db.add_records([
            (a.guild_id, a.user_id, a.kind, d, s, e)
            for d, s, e in split_by_day(a.started_at, end, day_start)
        ])

    def heartbeat(self, now: float | None = None) -> None:
        """1분마다 부른다. 봇이 갑자기 꺼져도 마지막 heartbeat까지는 기록을 살린다."""
        self.db.touch_active(self.clock() if now is None else now)

    def recover_after_restart(self) -> int:
        """봇이 새로 켜졌을 때: 꺼지기 전 공부 중이던 기록을 마지막 확인 시각에서 닫는다."""
        leftovers = self.db.all_active()
        for a in leftovers:
            self._finish(a, a.last_seen)
        return len(leftovers)

    def sync_guild(self, guild_id: int, present: Iterable[tuple[int, int, str | None]],
                   now: float | None = None) -> None:
        """지금 음성 채널에 있는 사람 목록 (user_id, channel_id, kind)으로 기록을 맞춘다.

        봇이 켜질 때나 연결이 다시 될 때 부른다. 목록에 없는데 기록이 남아 있는 사람은
        그 사이에 나간 것이라, 마지막으로 확인한 시각에서 기록을 닫는다.
        """
        now = self.clock() if now is None else now
        present = list(present)
        here = {user_id for user_id, _, _ in present}
        for a in self.db.all_active(guild_id):
            if a.user_id not in here:
                self._finish(a, a.last_seen)
        for user_id, channel_id, kind in present:
            self.update(guild_id, user_id, channel_id, kind, now)

    # ---------- 통계 ----------
    def usage(self, guild_id: int, start: date | None = None, end: date | None = None,
              user_id: int | None = None, now: float | None = None) -> Usage:
        """저장된 기록 + 지금 공부 중인 시간을 합친 사용량."""
        now = self.clock() if now is None else now
        result: Usage = defaultdict(lambda: defaultdict(lambda: {"cam": 0.0, "normal": 0.0}))
        for uid, day, kind, seconds in self.db.sums(guild_id, start, end, user_id):
            result[uid][date.fromisoformat(day)][kind] += seconds

        day_start = self.db.day_start_min(guild_id)
        for a in self.db.all_active(guild_id):
            if user_id is not None and a.user_id != user_id:
                continue
            if now - a.started_at < MIN_SECONDS:
                continue
            for d, s, e in split_by_day(a.started_at, now, day_start):
                if (start is None or d >= start) and (end is None or d <= end):
                    result[a.user_id][d][a.kind] += e - s
        return result

    def today(self, guild_id: int, now: float | None = None) -> date:
        now = self.clock() if now is None else now
        return study_date(now, self.db.day_start_min(guild_id))

    def ranking(self, guild_id: int, start: date, end: date, kind: str | None = None,
                now: float | None = None) -> list[tuple[int, float]]:
        """(user_id, 초) 목록, 많이 공부한 순. kind가 None이면 캠+일반 합계."""
        totals = []
        for uid, days in self.usage(guild_id, start, end, now=now).items():
            seconds = sum(v["cam"] + v["normal"] if kind is None else v[kind] for v in days.values())
            if seconds >= MIN_SECONDS:
                totals.append((uid, seconds))
        totals.sort(key=lambda t: (-t[1], t[0]))
        return totals

    def studying_now(self, guild_id: int, now: float | None = None) -> list[tuple[Active, float]]:
        """지금 공부 중인 사람과 이번에 앉은 뒤 지난 초, 오래 한 순."""
        now = self.clock() if now is None else now
        rows = [(a, now - a.started_at) for a in self.db.all_active(guild_id)]
        rows.sort(key=lambda t: -t[1])
        return rows


def totals_by_kind(days: dict[date, dict[str, float]]) -> dict[str, float]:
    out = {"cam": 0.0, "normal": 0.0}
    for v in days.values():
        out["cam"] += v["cam"]
        out["normal"] += v["normal"]
    return out
