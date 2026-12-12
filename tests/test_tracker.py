"""측정 규칙 시험: python -m pytest"""

from datetime import date, datetime

import pytest

from studybot.db import Storage
from studybot.render import week_chart
from studybot.timeutil import KST, format_duration, split_by_day
from studybot.tracker import Tracker, totals_by_kind

G = 1  # 서버
CAM_CH, NORMAL_CH, OFF_CH = 100, 200, 300
ALICE, BOB = 11, 22
MIN = 60


def kst(y, mo, d, h, mi=0, s=0) -> float:
    return datetime(y, mo, d, h, mi, s, tzinfo=KST).timestamp()


@pytest.fixture
def tracker(tmp_path):
    t = Tracker(Storage(str(tmp_path / "study.db")))
    t.db.set_channel_kind(G, CAM_CH, "cam")
    t.db.set_channel_kind(G, NORMAL_CH, "normal")
    t.db.set_channel_kind(G, OFF_CH, "none")
    return t


def move(t, user, channel, cam, now):
    t.update(G, user, channel, t.kind_for(G, channel, cam), now)


def totals(t, user, day, now):
    return totals_by_kind(t.usage(G, day, day, user_id=user, now=now).get(user, {}))


def test_normal_room(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, NORMAL_CH, False, start)
    move(tracker, ALICE, None, False, start + 30 * MIN)
    assert totals(tracker, ALICE, date(2026, 12, 14), start + 60 * MIN) == {"cam": 0, "normal": 30 * MIN}


def test_cam_on_off_switches_kind(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, CAM_CH, False, start)                # 캠 방, 캠 끔 → 일반
    move(tracker, ALICE, CAM_CH, True, start + 10 * MIN)      # 캠 켬 → 캠
    move(tracker, ALICE, CAM_CH, False, start + 30 * MIN)     # 캠 끔 → 일반
    move(tracker, ALICE, None, False, start + 35 * MIN)
    assert totals(tracker, ALICE, date(2026, 12, 14), start + 60 * MIN) == {
        "cam": 20 * MIN, "normal": 15 * MIN}


def test_cam_in_normal_room_is_normal(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, NORMAL_CH, True, start)
    move(tracker, ALICE, None, False, start + 10 * MIN)
    assert totals(tracker, ALICE, date(2026, 12, 14), start + 60 * MIN)["cam"] == 0


def test_moving_rooms_and_unset_channel_defaults_to_normal(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, CAM_CH, True, start)
    move(tracker, ALICE, 999, True, start + 5 * MIN)          # 종류를 정하지 않은 채널 → 일반
    move(tracker, ALICE, OFF_CH, True, start + 15 * MIN)      # 측정 안 함 채널
    move(tracker, ALICE, None, False, start + 60 * MIN)
    assert totals(tracker, ALICE, date(2026, 12, 14), start + 90 * MIN) == {
        "cam": 5 * MIN, "normal": 10 * MIN}


def test_mute_change_keeps_same_record(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, NORMAL_CH, False, start)
    move(tracker, ALICE, NORMAL_CH, False, start + 30)       # 마이크만 바꾼 것 같은 변화
    assert tracker.db.get_active(G, ALICE).started_at == start


def test_short_record_is_kept(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, NORMAL_CH, False, start)
    move(tracker, ALICE, None, False, start + 30)
    assert totals(tracker, ALICE, date(2026, 12, 14), start + 60)["normal"] == 30
    assert tracker.ranking(G, date(2026, 12, 14), date(2026, 12, 14), None, start + 60) == [(ALICE, 30)]


def test_split_at_4am(tracker):
    start = kst(2026, 12, 15, 3, 30)
    move(tracker, ALICE, NORMAL_CH, False, start)
    move(tracker, ALICE, None, False, start + 60 * MIN)
    later = start + 2 * 3600
    assert totals(tracker, ALICE, date(2026, 12, 14), later)["normal"] == 30 * MIN
    assert totals(tracker, ALICE, date(2026, 12, 15), later)["normal"] == 30 * MIN


def test_day_start_can_change(tracker):
    tracker.db.set_day_start_min(G, 0)  # 자정
    start = kst(2026, 12, 15, 3, 30)
    move(tracker, ALICE, NORMAL_CH, False, start)
    move(tracker, ALICE, None, False, start + 60 * MIN)
    assert totals(tracker, ALICE, date(2026, 12, 15), start + 2 * 3600)["normal"] == 60 * MIN
    assert tracker.today(G, kst(2026, 12, 15, 1)) == date(2026, 12, 15)


def test_restart_keeps_time_until_last_heartbeat(tmp_path):
    path = str(tmp_path / "study.db")
    t1 = Tracker(Storage(path))
    start = kst(2026, 12, 14, 10)
    t1.update(G, ALICE, NORMAL_CH, "normal", start)
    t1.heartbeat(start + 40 * MIN)
    t1.db.close()  # 봇이 갑자기 꺼짐

    t2 = Tracker(Storage(path))  # 다시 켜짐
    assert t2.recover_after_restart() == 1
    back = start + 50 * MIN
    t2.sync_guild(G, [(ALICE, NORMAL_CH, "normal")], back)  # 아직 채널에 있음 → 지금부터 다시 측정
    assert t2.db.get_active(G, ALICE).started_at == back
    assert totals(t2, ALICE, date(2026, 12, 14), back)["normal"] == 40 * MIN


def test_sync_closes_people_who_left(tracker):
    start = kst(2026, 12, 14, 10)
    tracker.update(G, ALICE, NORMAL_CH, "normal", start)
    tracker.update(G, BOB, NORMAL_CH, "normal", start)
    tracker.heartbeat(start + 20 * MIN)
    tracker.sync_guild(G, [(BOB, NORMAL_CH, "normal")], start + 25 * MIN)
    assert tracker.db.get_active(G, ALICE) is None
    assert tracker.db.get_active(G, BOB).started_at == start
    assert totals(tracker, ALICE, date(2026, 12, 14), start + 25 * MIN)["normal"] == 20 * MIN


def test_usage_includes_people_studying_now(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, CAM_CH, True, start)
    assert totals(tracker, ALICE, date(2026, 12, 14), start + 15 * MIN)["cam"] == 15 * MIN


def test_ranking(tracker):
    start = kst(2026, 12, 14, 10)
    move(tracker, ALICE, CAM_CH, True, start)
    move(tracker, BOB, NORMAL_CH, False, start)
    move(tracker, ALICE, None, False, start + 30 * MIN)
    move(tracker, BOB, None, False, start + 50 * MIN)
    day = date(2026, 12, 14)
    now = start + 2 * 3600
    assert tracker.ranking(G, day, day, None, now) == [(BOB, 50 * MIN), (ALICE, 30 * MIN)]
    assert tracker.ranking(G, day, day, "cam", now) == [(ALICE, 30 * MIN)]


def test_split_by_day_and_format():
    pieces = split_by_day(kst(2026, 12, 14, 23), kst(2026, 12, 16, 5), 240)
    assert [p[0] for p in pieces] == [date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)]
    assert format_duration(0) == "0분"
    assert format_duration(45) == "45초"
    assert format_duration(60) == "1분"
    assert format_duration(3600 + 5 * 60) == "1시간 5분"
    assert format_duration(7200) == "2시간"


def test_week_chart():
    monday = date(2026, 12, 14)
    days = {monday: {"cam": 3600, "normal": 3600}, date(2026, 12, 16): {"cam": 0, "normal": 1800}}
    chart = week_chart(monday, days, today=date(2026, 12, 16))
    lines = chart.split("```")[1].strip().splitlines()
    assert len(lines) == 7
    assert lines[0].startswith("월 ██████▒▒▒▒▒▒ 2시간")
    assert lines[2].endswith("30분 ◀")
    assert lines[1] == "화              -"
