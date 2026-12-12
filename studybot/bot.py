"""디스코드와 연결되는 부분: 음성 채널 변화 감지, 슬래시 명령어."""

from __future__ import annotations

import asyncio
import logging
import signal
from calendar import monthrange
from datetime import date, timedelta

import discord
from discord import app_commands
from discord.app_commands import Choice
from discord.ext import tasks

from . import render
from .timeutil import format_clock, format_duration, month_start, week_start
from .tracker import Tracker, totals_by_kind

log = logging.getLogger("studybot")

PERIOD_LABEL = {"today": "오늘", "week": "이번 주", "month": "이번 달", "all": "전체"}
CHANNEL_KIND_LABEL = {"cam": "📷 캠 공부", "normal": "📖 일반 공부", "none": "🚫 측정 안 함"}
RANK_SIZE = 10


def period_range(period: str, today: date) -> tuple[date | None, date | None]:
    if period == "today":
        return today, today
    if period == "week":
        monday = week_start(today)
        return monday, monday + timedelta(days=6)
    if period == "month":
        first = month_start(today)
        return first, first.replace(day=monthrange(first.year, first.month)[1])
    return None, None


def display_name(guild: discord.Guild, user_id: int) -> str:
    member = guild.get_member(user_id)
    if member is None:
        return f"<@{user_id}>"
    return discord.utils.escape_markdown(member.display_name)


class StudyBot(discord.Client):
    def __init__(self, tracker: Tracker):
        intents = discord.Intents.default()  # 서버·음성 상태 포함
        intents.members = True  # 음성 채널에 누가 있는지, 이름 보이기 (개발자 포털에서 켜야 함)
        super().__init__(intents=intents)
        self.tracker = tracker
        self.tree = app_commands.CommandTree(self)
        self._synced_guilds: set[int] = set()
        register_commands(self)

    # ---------- 켜고 끄기 ----------
    async def setup_hook(self) -> None:
        closed = self.tracker.recover_after_restart()
        if closed:
            log.info("봇이 꺼지기 전 공부 중이던 기록 %d개를 마지막 확인 시각까지 저장했습니다.", closed)
        self.heartbeat_loop.start()
        # 서버가 봇을 끌 때(SIGTERM) 꺼지는 시각까지 기록을 남기고 깔끔하게 끝낸다.
        try:
            loop = asyncio.get_running_loop()
            loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.create_task(self.close()))
        except (NotImplementedError, RuntimeError):
            pass  # 윈도우에서는 지원하지 않음

    async def on_ready(self) -> None:
        log.info("%s(으)로 로그인했습니다. 서버 %d개.", self.user, len(self.guilds))
        for guild in self.guilds:
            self.sync_guild(guild)
            await self.sync_commands(guild)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        self.sync_guild(guild)
        await self.sync_commands(guild)

    async def close(self) -> None:
        self.tracker.heartbeat()  # 꺼지는 시각까지 인정
        await super().close()

    async def sync_commands(self, guild: discord.Guild) -> None:
        """명령어를 서버에 바로 등록(전체 등록보다 빨리 보인다). 한 번 켤 때 서버마다 한 번."""
        if guild.id in self._synced_guilds:
            return
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        self._synced_guilds.add(guild.id)
        log.info("'%s' 서버에 명령어를 등록했습니다.", guild.name)

    @tasks.loop(seconds=60)
    async def heartbeat_loop(self) -> None:
        self.tracker.heartbeat()

    # ---------- 음성 채널 ----------
    def kind_of(self, member: discord.Member, channel) -> str | None:
        if channel is None:
            return None
        afk = member.guild.afk_channel
        if afk is not None and channel.id == afk.id:
            return None  # 잠수 채널은 측정하지 않는다
        voice = member.voice
        return self.tracker.kind_for(member.guild.id, channel.id, bool(voice and voice.self_video))

    def sync_guild(self, guild: discord.Guild) -> None:
        present = []
        for channel in [*guild.voice_channels, *guild.stage_channels]:
            for member in channel.members:
                if not member.bot:
                    present.append((member.id, channel.id, self.kind_of(member, channel)))
        self.tracker.sync_guild(guild.id, present)

    async def on_voice_state_update(self, member: discord.Member,
                                    before: discord.VoiceState, after: discord.VoiceState) -> None:
        if member.bot:
            return
        channel = after.channel
        self.tracker.update(member.guild.id, member.id,
                            channel.id if channel else None, self.kind_of(member, channel))


def register_commands(bot: StudyBot) -> None:
    tree = bot.tree
    tracker = bot.tracker

    period_choices = [Choice(name=PERIOD_LABEL[k], value=k) for k in ("today", "week", "month", "all")]
    rank_period_choices = period_choices[:3]
    basis_choices = [Choice(name="전체", value="all"), Choice(name="캠 공부", value="cam"),
                     Choice(name="일반 공부", value="normal")]
    channel_kind_choices = [Choice(name="캠 공부", value="cam"), Choice(name="일반 공부", value="normal"),
                            Choice(name="측정 안 함", value="none")]

    @tree.command(name="내기록", description="내 공부 시간을 봅니다 (캠·일반 나눠서)")
    @app_commands.guild_only()
    @app_commands.rename(period="기간")
    @app_commands.describe(period="볼 기간 (기본: 오늘)")
    @app_commands.choices(period=period_choices)
    async def my_record(interaction: discord.Interaction, period: Choice[str] | None = None):
        key = period.value if period else "today"
        guild = interaction.guild
        today = tracker.today(guild.id)
        start, end = period_range(key, today)
        days = tracker.usage(guild.id, start, end, user_id=interaction.user.id).get(interaction.user.id, {})

        embed = discord.Embed(
            title=f"📚 {display_name(guild, interaction.user.id)}님의 {PERIOD_LABEL[key]} 공부",
            description=render.summary_lines(totals_by_kind(days)),
            color=discord.Color.blurple(),
        )
        if key == "week":
            embed.add_field(name="요일별", value=render.week_chart(start, days, today), inline=False)
        if key == "all":
            studied = sum(1 for v in days.values() if v["cam"] + v["normal"] >= 60)
            embed.add_field(name="공부한 날", value=f"{studied}일", inline=False)
        day_start = format_clock(tracker.db.day_start_min(guild.id))
        embed.set_footer(text=f"오늘 = {today:%m월 %d일} · 하루는 {day_start}에 시작")
        await interaction.response.send_message(embed=embed)

    @tree.command(name="순위", description="공부 시간 순위를 봅니다")
    @app_commands.guild_only()
    @app_commands.rename(period="기간", basis="기준")
    @app_commands.describe(period="기간 (기본: 오늘)", basis="무엇으로 순위를 매길지 (기본: 전체)")
    @app_commands.choices(period=rank_period_choices, basis=basis_choices)
    async def ranking(interaction: discord.Interaction, period: Choice[str] | None = None,
                      basis: Choice[str] | None = None):
        period_key = period.value if period else "today"
        basis_key = basis.value if basis else "all"
        guild = interaction.guild
        start, end = period_range(period_key, tracker.today(guild.id))
        rows = tracker.ranking(guild.id, start, end, None if basis_key == "all" else basis_key)

        kind_label = render.KIND_LABEL[None if basis_key == "all" else basis_key]
        embed = discord.Embed(title=f"🏆 {PERIOD_LABEL[period_key]} 순위 · {kind_label}",
                              color=discord.Color.gold())
        if not rows:
            embed.description = "아직 기록이 없어요. 음성 채널에 들어가면 측정이 시작돼요!"
        else:
            top = [(display_name(guild, uid), sec) for uid, sec in rows[:RANK_SIZE]]
            embed.description = render.ranking_lines(top)
            ids = [uid for uid, _ in rows]
            if interaction.user.id in ids and ids.index(interaction.user.id) >= RANK_SIZE:
                rank = ids.index(interaction.user.id) + 1
                embed.add_field(name="내 순위",
                                value=f"{rank}위 — {format_duration(rows[rank - 1][1])}", inline=False)
        await interaction.response.send_message(embed=embed)

    @tree.command(name="공부중", description="지금 공부 중인 사람을 봅니다")
    @app_commands.guild_only()
    async def studying(interaction: discord.Interaction):
        guild = interaction.guild
        rows = tracker.studying_now(guild.id)
        embed = discord.Embed(title=f"✏️ 지금 공부 중 ({len(rows)}명)", color=discord.Color.green())
        if not rows:
            embed.description = "지금은 공부 중인 사람이 없어요."
        else:
            today = tracker.today(guild.id)
            usage = tracker.usage(guild.id, today, today)
            lines = []
            for a, elapsed in rows:
                icon = "📷" if a.kind == "cam" else "📖"
                total = sum(v["cam"] + v["normal"] for v in usage.get(a.user_id, {}).values())
                lines.append(f"{icon} {display_name(guild, a.user_id)} · <#{a.channel_id}> — "
                             f"이번에 **{format_duration(elapsed)}**째 (오늘 {format_duration(total)})")
            embed.description = "\n".join(lines)
        await interaction.response.send_message(embed=embed)

    @tree.command(name="채널설정", description="[관리자] 음성 채널의 공부 종류를 정합니다")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.rename(channel="채널", kind="종류")
    @app_commands.describe(channel="음성 채널", kind="캠 공부 / 일반 공부 / 측정 안 함")
    @app_commands.choices(kind=channel_kind_choices)
    async def set_channel(interaction: discord.Interaction,
                          channel: discord.VoiceChannel | discord.StageChannel, kind: Choice[str]):
        guild = interaction.guild
        tracker.db.set_channel_kind(guild.id, channel.id, kind.value)
        bot.sync_guild(guild)  # 지금 그 채널에 있는 사람의 기록 종류도 바로 바꾼다
        note = " (캠을 켠 동안만 캠 공부, 끄면 일반 공부)" if kind.value == "cam" else ""
        await interaction.response.send_message(
            f"{channel.mention} → **{CHANNEL_KIND_LABEL[kind.value]}**{note}", ephemeral=True)

    @tree.command(name="채널목록", description="음성 채널마다 정해진 공부 종류를 봅니다")
    @app_commands.guild_only()
    async def list_channels(interaction: discord.Interaction):
        guild = interaction.guild
        kinds = tracker.db.channel_kinds(guild.id)
        lines = []
        for channel in [*guild.voice_channels, *guild.stage_channels]:
            if guild.afk_channel and channel.id == guild.afk_channel.id:
                label = CHANNEL_KIND_LABEL["none"] + " (잠수 채널)"
            elif channel.id in kinds:
                label = CHANNEL_KIND_LABEL[kinds[channel.id]]
            else:
                label = CHANNEL_KIND_LABEL["normal"] + " (기본값)"
            lines.append(f"{channel.mention} — {label}")
        text = "\n".join(lines) or "음성 채널이 없어요."
        await interaction.response.send_message(
            text + "\n\n바꾸려면 관리자가 `/채널설정`을 쓰면 돼요.", ephemeral=True)

    @tree.command(name="하루시작", description="[관리자] 하루가 시작되는 시각을 보거나 바꿉니다")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.rename(hour="시", minute="분")
    @app_commands.describe(hour="0~23 (비워 두면 지금 설정만 보여 줌)", minute="0~59 (기본 0)")
    async def day_start(interaction: discord.Interaction,
                        hour: app_commands.Range[int, 0, 23] | None = None,
                        minute: app_commands.Range[int, 0, 59] = 0):
        guild = interaction.guild
        if hour is None:
            current = format_clock(tracker.db.day_start_min(guild.id))
            await interaction.response.send_message(
                f"지금은 하루가 **{current}**(한국 시간)에 시작해요.", ephemeral=True)
            return
        tracker.db.set_day_start_min(guild.id, hour * 60 + minute)
        await interaction.response.send_message(
            f"이제 하루가 **{format_clock(hour * 60 + minute)}**(한국 시간)에 시작해요.\n"
            "이미 저장된 기록의 날짜는 그대로이고, 앞으로 저장되는 기록부터 적용돼요.",
            ephemeral=True)

    @tree.error
    async def on_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
        log.exception("명령어 처리 중 오류", exc_info=error)
        message = "앗, 문제가 생겼어요. 잠시 뒤 다시 해 주세요."
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
