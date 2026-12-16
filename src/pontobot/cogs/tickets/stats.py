"""Funções de métricas, ranking e numeração de Tickets."""

from __future__ import annotations

import asyncio
import contextlib
import re
from collections import defaultdict
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from tortoise.expressions import F

from pontobot.database.models import Ticket, TicketStaffStat

RANKING_COLOR = 16766208
_TICKET_NUM_LOCKS: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)


async def get_guild_tz(bot: discord.Client | None, guild_id: int) -> ZoneInfo:
    """Retorna o fuso horário configurado do servidor ou America/Sao_Paulo."""
    db = getattr(bot, "db", None)
    if db is not None:
        guild_data = await db.get_guild(guild_id)
        if guild_data:
            with contextlib.suppress(ZoneInfoNotFoundError, ValueError, KeyError):
                return ZoneInfo(guild_data.timezone)
    return ZoneInfo("America/Sao_Paulo")


def next_ticket_number(category: discord.CategoryChannel) -> int:
    nums = [int(m.group(1)) for ch in category.text_channels if (m := re.match(r"^ticket-(\d+)", ch.name))]
    return (max(nums) + 1) if nums else 1


async def allocate_ticket_number(guild_id: int, category: discord.CategoryChannel) -> int:
    """Gera o próximo número de ticket de forma segura contra concorrência."""
    async with _TICKET_NUM_LOCKS[guild_id]:
        last = await Ticket.filter(guild_id=guild_id).order_by("-ticket_number").first()
        db_next = (last.ticket_number + 1) if last else 1
        return max(db_next, next_ticket_number(category))


async def record_ticket_claim(guild_id: int, staff_id: int) -> None:
    stat, _ = await TicketStaffStat.get_or_create(guild_id=guild_id, staff_id=staff_id)
    await TicketStaffStat.filter(id=stat.id).update(atendimentos=F("atendimentos") + 1)


async def record_ticket_rating(guild_id: int, staff_id: int | None, stars: int) -> None:
    if not staff_id:
        return
    stat, _ = await TicketStaffStat.get_or_create(guild_id=guild_id, staff_id=staff_id)
    await TicketStaffStat.filter(id=stat.id).update(
        total_ratings=F("total_ratings") + 1,
        rating_sum=F("rating_sum") + stars,
    )


async def build_ranking_embed(guild_id: int) -> discord.Embed:
    stats = await TicketStaffStat.filter(guild_id=guild_id).order_by("-atendimentos", "-rating_sum").limit(10)
    lines = []
    for idx, s in enumerate(stats, start=1):
        avg = (s.rating_sum / s.total_ratings) if s.total_ratings > 0 else 0.0
        lines.append(
            f"**{idx}.** <@{s.staff_id}> — `{s.atendimentos}` atendimento(s) • ⭐ `{avg:.1f}` ({s.total_ratings})"
        )
    return discord.Embed(
        title="🏆 Ranking de Atendimento — Tickets",
        description="\n".join(lines) if lines else "Nenhum atendimento registrado ainda.",
        color=RANKING_COLOR,
        timestamp=discord.utils.utcnow(),
    )
