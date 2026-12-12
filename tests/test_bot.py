"""디스코드 없이, 가짜 서버·멤버로 봇의 이벤트 처리와 명령어를 시험한다."""

import asyncio
import time
from types import SimpleNamespace

import pytest

from studybot.bot import StudyBot
from studybot.db import Storage
from studybot.tracker import Tracker

G, AFK, CAM, ROOM = 1, 50, 100, 200


class FakeGuild:
    def __init__(self):
        self.id = G
        self.name = "스터디"
        self.afk_channel = SimpleNamespace(id=AFK)
        self.members = {}
        self.voice_channels = [SimpleNamespace(id=c, mention=f"<#{c}>", members=[]) for c in (AFK, CAM, ROOM)]
        self.stage_channels = []

    def get_member(self, uid):
        return self.members.get(uid)

    def channel(self, cid):
        return next(c for c in self.voice_channels if c.id == cid)


def member(guild, uid, name, bot=False):
    m = SimpleNamespace(id=uid, display_name=name, bot=bot, guild=guild, voice=None)
    guild.members[uid] = m
    return m


def join(bot, m, cid, cam=False):
    """멤버를 채널로 옮기고 봇에게 음성 상태 이벤트를 보낸다."""
    guild = m.guild
    for c in guild.voice_channels:
        if m in c.members:
            c.members.remove(m)
    after = SimpleNamespace(channel=guild.channel(cid) if cid else None, self_video=cam)
    if cid:
        guild.channel(cid).members.append(m)
    m.voice = after if cid else None
    asyncio.run(bot.on_voice_state_update(m, None, after))


class FakeResponse:
    def __init__(self):
        self.sent = []

    async def send_message(self, content=None, *, embed=None, ephemeral=False):
        self.sent.append(SimpleNamespace(content=content, embed=embed, ephemeral=ephemeral))

    def is_done(self):
        return bool(self.sent)


def run_command(bot, name, user, **kwargs):
    interaction = SimpleNamespace(guild=user.guild, user=user, response=FakeResponse())
    asyncio.run(bot.tree.get_command(name).callback(interaction, **kwargs))
    return interaction.response.sent[0]


def choice(value):
    return SimpleNamespace(value=value)


@pytest.fixture
def setup(tmp_path):
    clock = SimpleNamespace(now=time.time())
    tracker = Tracker(Storage(str(tmp_path / "s.db")), clock=lambda: clock.now)
    bot = StudyBot(tracker)
    guild = FakeGuild()
    tracker.db.set_channel_kind(G, CAM, "cam")
    return bot, tracker, guild, clock


def test_voice_events(setup):
    bot, tracker, guild, clock = setup
    alice = member(guild, 1, "앨리스")
    music_bot = member(guild, 2, "노래봇", bot=True)

    join(bot, music_bot, ROOM)
    assert tracker.db.get_active(G, 2) is None          # 봇 계정은 측정 안 함

    join(bot, alice, CAM, cam=True)
    assert tracker.db.get_active(G, 1).kind == "cam"
    clock.now += 600
    join(bot, alice, CAM, cam=False)
    assert tracker.db.get_active(G, 1).kind == "normal"
    clock.now += 600
    join(bot, alice, AFK)
    assert tracker.db.get_active(G, 1) is None          # 잠수 채널은 측정 안 함


def test_commands(setup):
    bot, tracker, guild, clock = setup
    alice, bob = member(guild, 1, "앨리스"), member(guild, 3, "밥*별표*")
    join(bot, alice, CAM, cam=True)
    join(bot, bob, ROOM)
    clock.now += 3600

    sent = run_command(bot, "내기록", alice, period=choice("week"))
    assert "앨리스님의 이번 주" in sent.embed.title
    assert "캠 공부: **1시간**" in sent.embed.description
    assert "◀" in sent.embed.fields[0].value

    sent = run_command(bot, "내기록", alice, period=None)
    assert "합계: **1시간**" in sent.embed.description

    sent = run_command(bot, "순위", alice, period=None, basis=choice("cam"))
    assert "앨리스" in sent.embed.description and "밥" not in sent.embed.description

    sent = run_command(bot, "순위", alice, period=choice("month"), basis=None)
    assert "밥\\*별표\\*" in sent.embed.description    # 이름의 특수문자는 그대로 보이게 처리

    sent = run_command(bot, "공부중", alice)
    assert "(2명)" in sent.embed.title

    sent = run_command(bot, "채널설정", alice, channel=guild.channel(ROOM), kind=choice("none"))
    assert sent.ephemeral
    assert tracker.db.get_active(G, 3) is None          # 설정을 바꾸면 그 방에 있던 사람도 바로 반영

    sent = run_command(bot, "채널목록", alice)
    assert "<#200> — 🚫 측정 안 함" in sent.content and "잠수 채널" in sent.content

    sent = run_command(bot, "하루시작", alice, hour=None)
    assert "오전 4:00" in sent.content
    run_command(bot, "하루시작", alice, hour=6, minute=30)
    assert tracker.db.day_start_min(G) == 6 * 60 + 30
