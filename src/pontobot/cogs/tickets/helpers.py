"""Funções auxiliares, métricas e runtime JSON do Sistema de Tickets."""

from __future__ import annotations

import contextlib
import json
import re
from datetime import datetime
from pathlib import Path

import discord

from pontobot.database.models import TicketStaffStat
from pontobot.utils.modules import get_guild_module_config

PANEL_COLOR = 0xF1C40F
FEEDBACK_COLOR = 0xF1C40F
RANKING_COLOR = 16766208
RUNTIME_CONFIG_FILE = Path("data/ticket_panel_runtime.json")

DEFAULT_PANEL_TITLE = "Central de Atendimento e Suporte"
DEFAULT_PANEL_DESC = (
    "Bem-vindo à nossa **Central de Atendimento!**\n"
    "Selecione uma categoria abaixo para abrir um ticket exclusivo com a nossa equipe.\n\n"
    "❓ **Dúvidas** — Esclarecimentos e orientações\n"
    "🤝 **Parcerias** — Propostas de colaboração\n"
    "🚨 **Denúncias** — Reporte de infrações e problemas"
)
DEFAULT_PANEL_FOOTER = "Selecione uma categoria para iniciar seu atendimento."

TICKET_TYPES = [
    discord.SelectOption(label="Dúvidas", value="duvidas", emoji="❓"),
    discord.SelectOption(label="Parcerias", value="parcerias", emoji="🤝"),
    discord.SelectOption(label="Denúncias", value="denuncias", emoji="🚨"),
]


def _load_runtime_all() -> dict:
    if not RUNTIME_CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(RUNTIME_CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_runtime_settings(guild_id: int) -> dict:
    data = _load_runtime_all()
    bucket = data.get(str(guild_id), {})
    return dict(bucket) if isinstance(bucket, dict) else {}


def save_runtime_settings(guild_id: int, **kwargs: object) -> dict:
    data = _load_runtime_all()
    bucket = dict(data.get(str(guild_id), {})) if isinstance(data.get(str(guild_id)), dict) else {}
    for k, v in kwargs.items():
        if v is None:
            bucket.pop(k, None)
        else:
            bucket[k] = v
    data[str(guild_id)] = bucket
    RUNTIME_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    RUNTIME_CONFIG_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return bucket


def set_ticket_type_category(guild_id: int, ticket_type: str, category_id: int) -> None:
    runtime = get_runtime_settings(guild_id)
    cats = dict(runtime.get("ticket_categories", {})) if isinstance(runtime.get("ticket_categories"), dict) else {}
    cats[ticket_type] = category_id
    save_runtime_settings(guild_id, ticket_categories=cats)


def parse_id(val: object) -> int | None:
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.isdigit():
        return int(val)
    return None


async def record_ticket_claim(guild_id: int, staff_id: int) -> None:
    stat, _ = await TicketStaffStat.get_or_create(guild_id=guild_id, staff_id=staff_id)
    stat.atendimentos += 1
    await stat.save(update_fields=["atendimentos"])


async def record_ticket_rating(guild_id: int, staff_id: int | None, stars: int) -> None:
    if not staff_id:
        return
    stat, _ = await TicketStaffStat.get_or_create(guild_id=guild_id, staff_id=staff_id)
    stat.total_ratings += 1
    stat.rating_sum += stars
    await stat.save(update_fields=["total_ratings", "rating_sum"])


async def build_ranking_embed(guild_id: int) -> discord.Embed:
    stats = await TicketStaffStat.filter(guild_id=guild_id).order_by("-atendimentos", "-rating_sum").limit(10)
    lines = []
    for idx, s in enumerate(stats, start=1):
        avg = (s.rating_sum / s.total_ratings) if s.total_ratings > 0 else 0.0
        lines.append(
            f"**{idx}.** <@{s.staff_id}> — `{s.atendimentos}` atendimento(s) • ⭐ `{avg:.1f}` ({s.total_ratings})"
        )
    embed = discord.Embed(
        title="🏆 Ranking de Atendimento — Tickets",
        description="\n".join(lines) if lines else "Nenhum atendimento registrado ainda.",
        color=RANKING_COLOR,
        timestamp=discord.utils.utcnow(),
    )
    return embed


async def sync_ranking_channel(bot: discord.Client, guild_id: int, force_new: bool = False) -> discord.Message | None:
    runtime = get_runtime_settings(guild_id)
    target_channel_id = parse_id(runtime.get("ranking_channel_id"))
    if not target_channel_id:
        config = await get_guild_module_config(guild_id)
        target_channel_id = config.ticket_log_channel_id
    if not target_channel_id:
        return None
    ch = bot.get_channel(target_channel_id)
    if not isinstance(ch, discord.TextChannel):
        return None

    embed = await build_ranking_embed(guild_id)
    msg_id = runtime.get("ranking_message_id")
    if msg_id and not force_new:
        try:
            msg = await ch.fetch_message(int(msg_id))
            await msg.edit(embed=embed)
            return msg
        except discord.HTTPException:
            pass
    try:
        msg = await ch.send(embed=embed)
        save_runtime_settings(guild_id, ranking_message_id=msg.id)
        return msg
    except discord.HTTPException:
        return None


def has_support_role(member: discord.Member, role_id: int | None) -> bool:
    return bool(role_id and any(r.id == role_id for r in member.roles))


def is_staff(member: discord.Member, role_id: int | None, opener_id: int | None = None) -> bool:
    if member.bot or (opener_id is not None and member.id == opener_id):
        return False
    return bool(
        member.guild_permissions.manage_channels
        or member.guild_permissions.administrator
        or has_support_role(member, role_id)
    )


def next_ticket_number(category: discord.CategoryChannel) -> int:
    nums = [int(m.group(1)) for ch in category.text_channels if (m := re.match(r"^ticket-(\d+)", ch.name))]
    return (max(nums) + 1) if nums else 1


def parse_topic(topic: str | None) -> tuple[int | None, int | None]:
    if not topic:
        return None, None
    opener = re.search(r"\((\d{17,20})\)", topic)
    staff = re.search(r"staff:(\d{17,20})", topic)
    return (int(opener.group(1)) if opener else None, int(staff.group(1)) if staff else None)


async def set_claimed_staff(channel: discord.TextChannel, staff: discord.Member) -> None:
    base = re.sub(r"\s*\|\s*staff:\d{17,20}", "", channel.topic or "").strip(" |")
    new_topic = f"{base} | staff:{staff.id}" if base else f"staff:{staff.id}"
    with contextlib.suppress(discord.HTTPException):
        await channel.edit(topic=new_topic[:1024])


async def find_staff(
    channel: discord.TextChannel, role_id: int | None, opener_id: int | None, closer: discord.Member
) -> discord.Member | None:
    _, claimed_id = parse_topic(channel.topic)
    if claimed_id and (claimed := channel.guild.get_member(claimed_id)) and not claimed.bot:
        return claimed
    try:
        async for msg in channel.history(limit=100):
            if isinstance(msg.author, discord.Member) and is_staff(msg.author, role_id, opener_id):
                return msg.author
    except discord.HTTPException:
        pass
    return closer if is_staff(closer, role_id, opener_id) else None


def build_ticket_open_embed(
    user: discord.Member, num: int, cat_label: str, cat_emoji: str, created_at: datetime
) -> discord.Embed:
    ts = int(created_at.timestamp())
    embed = discord.Embed(
        title=f"「 {cat_emoji} {cat_label} 」• Ticket #{num}",
        description=(
            f"👤 **Usuário:** {user.mention}\n"
            f"🆔 **ID:**\n```\n{user.id}\n```\n"
            f"📂 **Categoria:** {cat_emoji} {cat_label}\n"
            f"🕒 **Aberto em:** <t:{ts}:F> (<t:{ts}:R>)\n\n"
            "Descreva seu problema detalhadamente. Um membro da equipe irá atendê-lo em breve."
        ),
        color=PANEL_COLOR,
    )
    if user.display_avatar:
        embed.set_thumbnail(url=user.display_avatar.url)
    return embed


def ticket_overwrites(
    guild: discord.Guild, opener: discord.Member, support_role: discord.Role | None
) -> dict[discord.abc.Snowflake, discord.PermissionOverwrite]:
    overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        opener: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True, attach_files=True
        ),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, manage_channels=True, read_message_history=True
        ),
    }
    if support_role:
        overwrites[support_role] = discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True
        )
    return overwrites
