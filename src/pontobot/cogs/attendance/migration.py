"""Rotina de migração de histórico do canal de ponto para o novo fluxo por painel."""

from __future__ import annotations

import asyncio
import contextlib
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

import discord

from pontobot.database.models import Attendance, Member

from .runtime import (
    PresenceLogView,
    get_daily_log_message_id,
    get_presence_log_channel_id,
    get_presence_panel_color,
    safe_zoneinfo,
    save_daily_log_message_id,
)

_MIGRATION_LOCKS: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
_DAILY_LOG_LOCKS: dict[tuple[int, str], asyncio.Lock] = defaultdict(asyncio.Lock)


async def migrate_guild_attendance_history(
    bot: discord.Client, guild: discord.Guild, guild_data
) -> tuple[int, int, int]:
    """Preserva membros/registros atuais e importa mensagens antigas de !ponto/!checkin do canal.

    Returns:
        Tupla ``(total_members, existing_records, recovered_records)``.
    """
    async with _MIGRATION_LOCKS[guild.id]:
        db = bot.db  # type: ignore[attr-defined]
        existing_records = await Attendance.filter(member__guild_id=guild.id).count()
        channel = guild.get_channel(guild_data.clock_channel_id)
        recovered = 0

        if isinstance(channel, discord.TextChannel):
            tz = safe_zoneinfo(guild_data.timezone)
            server_members = {m.id for m in guild.members}
            async for msg in channel.history(limit=None, oldest_first=True):
                if (
                    msg.author.bot
                    or msg.content.strip().lower() not in {"!ponto", "!checkin"}
                    or msg.author.id not in server_members
                ):
                    continue
                local_dt = msg.created_at.astimezone(tz)
                member = await db.ensure_member(
                    guild.id,
                    msg.author.id,
                    msg.author.name,
                    msg.author.display_name,
                    local_dt.date(),
                )
                if await db.register_attendance(member, local_dt):
                    recovered += 1
            await db.set_last_verification(guild.id, datetime.now(tz))

        total_members = await Member.filter(guild_id=guild.id).count()
        return total_members, existing_records, recovered


def build_daily_presence_view(
    guild: discord.Guild,
    all_members: list,
    day_attendance: dict[int, datetime],
    day: date,
    tz: ZoneInfo,
    special_role_id: int | None,
) -> PresenceLogView | None:
    """Constrói o Container V2 da lista diária com ✅ (presentes) e ❌ (pendentes)."""
    present_lines: list[str] = []
    absent_lines: list[str] = []

    for member_db in all_members:
        uid = member_db.user.user_id
        discord_member = guild.get_member(uid)
        reg_date = (
            member_db.registered_at
            if isinstance(member_db.registered_at, date)
            else member_db.registered_at.date()
        )
        if discord_member and special_role_id and any(role.id == special_role_id for role in discord_member.roles):
            present_lines.append(f"✅ <@{uid}> (`Isento`)")
        elif uid in day_attendance:
            dt = day_attendance[uid]
            local_dt = dt.astimezone(tz) if dt.tzinfo is not None else dt
            present_lines.append(f"✅ <@{uid}> (`{local_dt.strftime('%H:%M')}`)")
        elif day >= reg_date:
            absent_lines.append(f"❌ <@{uid}>")

    total_count = len(present_lines) + len(absent_lines)
    if total_count == 0:
        return None

    header = (
        f"📊 **Presentes:** `{len(present_lines)}/{total_count}` • **Não bateram:** `{len(absent_lines)}`\n"
        "Legenda: ✅ Presente | ❌ Não bateu ponto\n"
    )
    lines_text = "\n".join(present_lines + absent_lines)
    if len(lines_text) > 3400:
        lines_text = lines_text[:3396] + "\n..."

    day_dt = datetime.combine(day, datetime.min.time(), tzinfo=tz)
    return PresenceLogView(
        f"📅 Presença — {day.strftime('%d/%m/%Y')}",
        f"{header}\n{lines_text}",
        guild.name,
        accent_color=get_presence_panel_color(guild.id),
        unix_ts=int(day_dt.timestamp()),
    )


async def upsert_daily_presence_log(
    bot: discord.Client, guild: discord.Guild, guild_data, target_date: date
) -> discord.Message | None:
    """Cria ou atualiza automaticamente a mensagem da lista de presença do dia no canal de logs."""
    log_channel_id = get_presence_log_channel_id(guild.id)
    if not log_channel_id:
        return None
    channel = guild.get_channel(log_channel_id)
    if not isinstance(channel, discord.TextChannel):
        return None

    day_iso = target_date.isoformat()
    async with _DAILY_LOG_LOCKS[(guild.id, day_iso)]:
        db = bot.db  # type: ignore[attr-defined]
        all_members = await db.get_guild_members(guild.id)
        day_attendance = await db.get_day_attendance(guild.id, target_date)
        tz = safe_zoneinfo(guild_data.timezone)
        view = build_daily_presence_view(
            guild, all_members, day_attendance, target_date, tz, guild_data.special_role_id
        )
        if view is None:
            return None

        msg_id = get_daily_log_message_id(guild.id, day_iso)
        if msg_id:
            try:
                msg = await channel.fetch_message(msg_id)
                await msg.edit(view=view, allowed_mentions=discord.AllowedMentions(users=True))
                return msg
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                pass

        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            msg = await channel.send(view=view, allowed_mentions=discord.AllowedMentions(users=True))
            save_daily_log_message_id(guild.id, day_iso, msg.id)
            return msg
    return None


async def send_migrated_daily_presence_logs(
    bot: discord.Client, guild: discord.Guild, guild_data, *, refresh_existing: bool = False
) -> int:
    """Envia no canal de logs os dias ainda não migrados (e atualiza existentes se refresh_existing=True)."""
    log_channel_id = get_presence_log_channel_id(guild.id)
    if not log_channel_id:
        return 0
    channel = guild.get_channel(log_channel_id)
    if not isinstance(channel, discord.TextChannel):
        return 0

    db = bot.db  # type: ignore[attr-defined]
    all_members = await db.get_guild_members(guild.id)
    all_attendance = await db.get_attendance_for_period(guild.id, None)
    if not all_members or not all_attendance:
        return 0

    tz = safe_zoneinfo(guild_data.timezone)
    sent_days = 0
    for day in sorted(all_attendance.keys()):
        day_iso = day.isoformat()
        async with _DAILY_LOG_LOCKS[(guild.id, day_iso)]:
            existing_id = get_daily_log_message_id(guild.id, day_iso)
            if existing_id is not None and not refresh_existing:
                continue
            view = build_daily_presence_view(
                guild, all_members, all_attendance[day], day, tz, guild_data.special_role_id
            )
            if view is None:
                continue
            if existing_id is not None:
                try:
                    msg = await channel.fetch_message(existing_id)
                    await msg.edit(view=view, allowed_mentions=discord.AllowedMentions(users=True))
                    sent_days += 1
                    continue
                except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                    pass
            with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                msg = await channel.send(view=view, allowed_mentions=discord.AllowedMentions(users=True))
                save_daily_log_message_id(guild.id, day_iso, msg.id)
                sent_days += 1
        if len(all_attendance) > 1:
            await asyncio.sleep(1.0)

    return sent_days
