"""기록 저장소(SQLite 파일 하나).

표 4개:
- records: 끝난 공부 기록. 하루 경계에서 잘라 한 줄에 하루치만 넣는다.
- active: 지금 공부 중인 사람. 봇이 꺼져도 남아 있어서, 다시 켜질 때 기록을 살린다.
- channel_kinds: 채널마다 정한 종류(cam / normal / none).
- guild_settings: 서버마다 하루가 시작되는 시각(분 단위, 기본 240 = 새벽 4시).
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import date

DEFAULT_DAY_START_MIN = 4 * 60  # 새벽 4시
KINDS = ("cam", "normal")
CHANNEL_KINDS = ("cam", "normal", "none")

SCHEMA = """
create table if not exists records (
    id integer primary key,
    guild_id integer not null,
    user_id integer not null,
    kind text not null check (kind in ('cam', 'normal')),
    study_date text not null,          -- 'YYYY-MM-DD'
    start_ts real not null,
    end_ts real not null
);
create index if not exists records_by_date on records (guild_id, study_date);

create table if not exists active (
    guild_id integer not null,
    user_id integer not null,
    channel_id integer not null,
    kind text not null check (kind in ('cam', 'normal')),
    started_at real not null,
    last_seen real not null,           -- 1분마다 갱신. 봇이 갑자기 꺼지면 여기까지 인정한다.
    primary key (guild_id, user_id)
);

create table if not exists channel_kinds (
    guild_id integer not null,
    channel_id integer not null,
    kind text not null check (kind in ('cam', 'normal', 'none')),
    primary key (guild_id, channel_id)
);

create table if not exists guild_settings (
    guild_id integer primary key,
    day_start_min integer not null
);
"""


@dataclass
class Active:
    guild_id: int
    user_id: int
    channel_id: int
    kind: str
    started_at: float
    last_seen: float


class Storage:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.execute("pragma journal_mode=wal")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- 설정 ----------
    def day_start_min(self, guild_id: int) -> int:
        row = self.conn.execute(
            "select day_start_min from guild_settings where guild_id = ?", (guild_id,)
        ).fetchone()
        return row[0] if row else DEFAULT_DAY_START_MIN

    def set_day_start_min(self, guild_id: int, minutes: int) -> None:
        self.conn.execute(
            "insert into guild_settings (guild_id, day_start_min) values (?, ?) "
            "on conflict (guild_id) do update set day_start_min = excluded.day_start_min",
            (guild_id, minutes),
        )
        self.conn.commit()

    def channel_kind(self, guild_id: int, channel_id: int) -> str | None:
        """정해 둔 종류. 정한 적 없으면 None."""
        row = self.conn.execute(
            "select kind from channel_kinds where guild_id = ? and channel_id = ?",
            (guild_id, channel_id),
        ).fetchone()
        return row[0] if row else None

    def set_channel_kind(self, guild_id: int, channel_id: int, kind: str) -> None:
        self.conn.execute(
            "insert into channel_kinds (guild_id, channel_id, kind) values (?, ?, ?) "
            "on conflict (guild_id, channel_id) do update set kind = excluded.kind",
            (guild_id, channel_id, kind),
        )
        self.conn.commit()

    def channel_kinds(self, guild_id: int) -> dict[int, str]:
        rows = self.conn.execute(
            "select channel_id, kind from channel_kinds where guild_id = ?", (guild_id,)
        )
        return dict(rows.fetchall())

    # ---------- 지금 공부 중 ----------
    def get_active(self, guild_id: int, user_id: int) -> Active | None:
        row = self.conn.execute(
            "select * from active where guild_id = ? and user_id = ?", (guild_id, user_id)
        ).fetchone()
        return Active(*row) if row else None

    def all_active(self, guild_id: int | None = None) -> list[Active]:
        if guild_id is None:
            rows = self.conn.execute("select * from active")
        else:
            rows = self.conn.execute("select * from active where guild_id = ?", (guild_id,))
        return [Active(*r) for r in rows.fetchall()]

    def start_active(self, a: Active) -> None:
        self.conn.execute(
            "insert or replace into active values (?, ?, ?, ?, ?, ?)",
            (a.guild_id, a.user_id, a.channel_id, a.kind, a.started_at, a.last_seen),
        )
        self.conn.commit()

    def remove_active(self, guild_id: int, user_id: int) -> None:
        self.conn.execute(
            "delete from active where guild_id = ? and user_id = ?", (guild_id, user_id)
        )
        self.conn.commit()

    def touch_active(self, now: float) -> None:
        self.conn.execute("update active set last_seen = ?", (now,))
        self.conn.commit()

    # ---------- 끝난 기록 ----------
    def add_records(self, rows: list[tuple[int, int, str, date, float, float]]) -> None:
        """rows: (guild_id, user_id, kind, study_date, start_ts, end_ts)"""
        self.conn.executemany(
            "insert into records (guild_id, user_id, kind, study_date, start_ts, end_ts) "
            "values (?, ?, ?, ?, ?, ?)",
            [(g, u, k, d.isoformat(), s, e) for g, u, k, d, s, e in rows],
        )
        self.conn.commit()

    def sums(
        self,
        guild_id: int,
        start: date | None = None,
        end: date | None = None,
        user_id: int | None = None,
    ) -> list[tuple[int, str, str, float]]:
        """(user_id, study_date, kind, 초) 합계 목록. start~end는 날짜 범위(둘 다 포함)."""
        sql = (
            "select user_id, study_date, kind, sum(end_ts - start_ts) from records "
            "where guild_id = ?"
        )
        args: list = [guild_id]
        if start is not None:
            sql += " and study_date >= ?"
            args.append(start.isoformat())
        if end is not None:
            sql += " and study_date <= ?"
            args.append(end.isoformat())
        if user_id is not None:
            sql += " and user_id = ?"
            args.append(user_id)
        sql += " group by user_id, study_date, kind"
        return self.conn.execute(sql, args).fetchall()
