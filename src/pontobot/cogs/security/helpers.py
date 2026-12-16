"""Funções auxiliares de punição e limpeza do módulo de Segurança."""

from __future__ import annotations

import contextlib
import time
from datetime import timedelta

import discord

SPAM_MAX_MESSAGES = 5
SPAM_WINDOW_SECONDS = 5.0
SPAM_REPEAT_COUNT = 3
SPAM_REPEAT_WINDOW_SECONDS = 10.0
SPAM_TIMEOUT_MINUTES = 30


class AntiSpamNoticeView(discord.ui.LayoutView):
    """Contêiner V2 para avisos e punições de Segurança (Anti-Raid e Anti-Spam)."""

    def __init__(
        self,
        title: str,
        description: str,
        guild_name: str,
        timestamp_str: str = "",
        accent_color: int = 0x5865F2,
        *,
        unix_ts: int | None = None,
    ) -> None:
        super().__init__(timeout=None)
        body = f"### {title}\n{description}" if title else description
        ts = unix_ts if unix_ts is not None else int(time.time())
        footer = f"-# Sistema de Segurança • {guild_name} • <t:{ts}:F>"
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(body),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.TextDisplay(footer),
                accent_color=accent_color,
            )
        )


async def send_security_notice(
    channel: discord.abc.Messageable | None,
    title: str,
    description: str,
    guild_name: str,
    accent_color: int,
    *,
    unix_ts: int | None = None,
    delete_after: float | None = None,
) -> None:
    """Envia um Contêiner V2 de segurança com rodapé universal (servidor + data/dia)."""
    if channel is None:
        return
    view = AntiSpamNoticeView(
        title,
        description,
        guild_name,
        accent_color=accent_color,
        unix_ts=unix_ts,
    )
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await channel.send(
            view=view,
            delete_after=delete_after,
            allowed_mentions=discord.AllowedMentions(users=True),
        )


async def delete_spam_messages(channel: discord.abc.Messageable, messages: list[discord.Message]) -> None:
    """Remove mensagens detectadas como spam/flood."""
    unique_msgs = list({msg.id: msg for msg in messages}.values())
    if not unique_msgs:
        return
    if len(unique_msgs) > 1 and isinstance(channel, (discord.TextChannel, discord.Thread)):
        try:
            await channel.delete_messages(unique_msgs, reason="Anti-Spam: Remoção automática de spam/flood.")
            return
        except (discord.Forbidden, discord.HTTPException):
            pass
    for msg in unique_msgs:
        with contextlib.suppress(discord.Forbidden, discord.NotFound, discord.HTTPException):
            await msg.delete()


async def strip_member_roles(member: discord.Member, guild: discord.Guild, reason: str) -> bool:
    """Remove cargos removíveis de um membro, preservando @everyone, gerenciados e superiores ao bot."""
    try:
        keep = [
            r
            for r in member.roles
            if r.is_default() or r.managed or (guild.me is not None and r >= guild.me.top_role)
        ]
        if len(keep) < len(member.roles):
            await member.edit(roles=keep, reason=reason)
            return True
    except (discord.Forbidden, discord.HTTPException):
        pass
    return False


async def apply_antispam_punishment(
    member: discord.Member,
    guild: discord.Guild,
    master_role_id: int | None,
) -> str:
    """Aplica punição na reincidência (2/2) de spam e retorna a descrição."""
    if member.bot:
        try:
            await member.kick(reason="Anti-Spam: Bot reincidente (2/2) em spam/flood.")
            return "foi **expulso do servidor**."
        except (discord.Forbidden, discord.HTTPException):
            return "teve as mensagens de spam removidas (não foi possível expulsar o bot)."

    if member.id == guild.owner_id:
        return "teve as mensagens de spam removidas (não foi possível aplicar timeout)."

    is_admin = member.guild_permissions.administrator
    has_master = bool(master_role_id and any(r.id == master_role_id for r in member.roles))
    roles_stripped = False

    if is_admin or has_master:
        roles_stripped = await strip_member_roles(
            member, guild, "Anti-Spam: Remoção de cargos para aplicação de timeout (2/2)."
        )

    try:
        await member.timeout(
            timedelta(minutes=SPAM_TIMEOUT_MINUTES),
            reason="Anti-Spam: Reincidência (2/2) de spam/flood.",
        )
        if roles_stripped:
            return f"teve os cargos removidos e recebeu um **timeout de {SPAM_TIMEOUT_MINUTES} minutos**."
        return f"recebeu um **timeout de {SPAM_TIMEOUT_MINUTES} minutos**."
    except (discord.Forbidden, discord.HTTPException):
        return "teve as mensagens de spam removidas (não foi possível aplicar timeout)."
