"""Views de notificação em DM (Components V2) do módulo de Recrutamento."""

from __future__ import annotations

import contextlib
from datetime import datetime
from zoneinfo import ZoneInfo

import discord


async def get_guild_now(bot: discord.Client, guild_id: int) -> datetime:
    """Retorna o horário atual no fuso horário configurado do servidor."""
    tz = ZoneInfo("UTC")
    db = getattr(bot, "db", None)
    if db is not None:
        guild_data = await db.get_guild(guild_id)
        if guild_data:
            tz = ZoneInfo(guild_data.timezone)
    return datetime.now(tz)


class AprovacaoDMView(discord.ui.LayoutView):
    """Notificação em DM (Components V2) enviada ao membro aprovado na equipe."""

    def __init__(
        self,
        member_name: str,
        guild_name: str,
        role_name: str,
        sent_at: datetime,
    ) -> None:
        super().__init__(timeout=None)
        texto = (
            f"# 🎉 Parabéns, {member_name}!\n\n"
            f"Você foi **aprovado(a)** na seleção para a equipe de **{guild_name}**!\n\n"
            f"🎖️ **Cargo recebido:** **{role_name}**\n"
            "🔓 Suas **permissões e canais da equipe** já foram liberados para visualização."
        )
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(texto),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.TextDisplay(
                    f"-# Sistema de Formulário • {guild_name} • {sent_at.strftime('%d/%m/%Y %H:%M')}"
                ),
                accent_color=0x2ECC71,
            )
        )


async def send_approval_dm(
    bot: discord.Client,
    guild: discord.Guild,
    membro: discord.Member,
    cargo: discord.Role | None,
) -> None:
    """Envia a DM em Contêiner (Components V2) ao membro aprovado."""
    now = await get_guild_now(bot, guild.id)
    role_name = cargo.name if cargo else "Cargo da Equipe"
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await membro.send(
            view=AprovacaoDMView(
                member_name=membro.display_name,
                guild_name=guild.name,
                role_name=role_name,
                sent_at=now,
            )
        )
