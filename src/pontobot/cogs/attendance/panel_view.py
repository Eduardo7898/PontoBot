"""Painel persistente de Registro e Bate-Ponto (Components V2)."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime

import discord

from pontobot.i18n import t
from pontobot.utils.embeds import create_base_embed
from pontobot.utils.modules import require_module_enabled

from .migration import upsert_daily_presence_log
from .runtime import get_presence_panel_color, safe_zoneinfo

_USER_LOCKS: dict[tuple[int, int], asyncio.Lock] = defaultdict(asyncio.Lock)


class PresencePanelView(discord.ui.LayoutView):
    """Painel com botões persistentes para cadastro e registro de ponto diário."""

    def __init__(self, guild_name: str = "Servidor", accent_color: int | None = None) -> None:
        super().__init__(timeout=None)
        color = accent_color if accent_color is not None else get_presence_panel_color(0)

        reg_btn = discord.ui.Button(
            label="Registrar-se",
            emoji="📋",
            style=discord.ButtonStyle.primary,
            custom_id="presence:register",
        )
        clock_btn = discord.ui.Button(
            label="Bater Ponto",
            emoji="⏰",
            style=discord.ButtonStyle.success,
            custom_id="presence:clock_in",
        )
        reg_btn.callback = self.on_register
        clock_btn.callback = self.on_clock_in

        body = (
            f"# ⏰ Controle de Presença — {guild_name}\n\n"
            "Utilize os botões abaixo para participar do sistema de ponto:\n\n"
            "• 📋 **Registrar-se** — Realize seu cadastro inicial no sistema.\n"
            "• ⏰ **Bater Ponto** — Registre sua presença diária após estar cadastrado."
        )
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(body),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.ActionRow(reg_btn, clock_btn),
                discord.ui.TextDisplay(f"-# Sistema de Presença • {guild_name}"),
                accent_color=color,
            )
        )

    @classmethod
    def for_guild(cls, guild: discord.Guild) -> PresencePanelView:
        return cls(guild_name=guild.name, accent_color=get_presence_panel_color(guild.id))

    async def on_register(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "presence"):
            return

        bot = interaction.client
        db = getattr(bot, "db", None)
        guild_data = await db.get_guild(interaction.guild.id) if db else None
        if not guild_data:
            return await interaction.response.send_message(
                t("common.unconfigured_guild_short", lang=interaction.locale),
                ephemeral=True,
            )

        async with _USER_LOCKS[(interaction.guild.id, interaction.user.id)]:
            existing = await db.get_member(interaction.guild.id, interaction.user.id)
            if existing is not None:
                reg_date = (
                    existing.registered_at.strftime("%d/%m/%Y")
                    if hasattr(existing.registered_at, "strftime")
                    else str(existing.registered_at)
                )
                return await interaction.response.send_message(
                    f"📋 Você já está registrado(a) no sistema de ponto desde `{reg_date}`! "
                    "Clique em **⏰ Bater Ponto** para registrar sua presença.",
                    ephemeral=True,
                )

            tz = safe_zoneinfo(guild_data.timezone)
            now = datetime.now(tz)
            today = now.date()
            await db.ensure_member(
                interaction.guild.id,
                interaction.user.id,
                interaction.user.name,
                interaction.user.display_name,
                today,
            )
            await interaction.response.send_message(
                f"✅ Cadastro realizado com sucesso, {interaction.user.mention}! "
                "Agora você já pode usar o botão **⏰ Bater Ponto**.",
                ephemeral=True,
            )
            await upsert_daily_presence_log(bot, interaction.guild, guild_data, today)

    async def on_clock_in(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "presence"):
            return

        bot = interaction.client
        db = getattr(bot, "db", None)
        guild_data = await db.get_guild(interaction.guild.id) if db else None
        if not guild_data:
            return await interaction.response.send_message(
                t("common.unconfigured_guild_short", lang=interaction.locale),
                ephemeral=True,
            )

        async with _USER_LOCKS[(interaction.guild.id, interaction.user.id)]:
            lang = guild_data.language
            member = await db.get_member(interaction.guild.id, interaction.user.id)
            if member is None:
                return await interaction.response.send_message(
                    "⚠️ Você ainda não está registrado(a) no sistema de ponto. "
                    "Clique primeiro em **📋 Registrar-se** neste painel.",
                    ephemeral=True,
                )

            tz = safe_zoneinfo(guild_data.timezone)
            now = datetime.now(tz)
            member = await db.ensure_member(
                interaction.guild.id,
                interaction.user.id,
                interaction.user.name,
                interaction.user.display_name,
                member.registered_at,
            )

            embed_colors = getattr(bot, "embed_colors", {"success": 0x2ECC71, "warning": 0xF1C40F})
            if not await db.register_attendance(member, now):
                dup_embed = create_base_embed(
                    embed_colors,
                    t("attendance.duplicate_record_title", lang=lang),
                    t("attendance.duplicate_record_desc", lang=lang, user=interaction.user.mention),
                    "warning",
                )
                return await interaction.response.send_message(embed=dup_embed, ephemeral=True)

            await db.set_last_verification(interaction.guild.id, now)

            success_embed = discord.Embed(
                title=t("attendance.confirmed_title", lang=lang),
                color=embed_colors["success"],
                timestamp=now,
            )
            success_embed.set_thumbnail(url=interaction.user.display_avatar.url)
            success_embed.set_footer(text=t("attendance.footer", lang=lang))
            for name, value in (
                (t("attendance.field_member", lang=lang), interaction.user.mention),
                (t("attendance.field_nickname", lang=lang), interaction.user.display_name),
                (t("attendance.field_date", lang=lang), now.strftime("%d/%m/%Y")),
                (t("attendance.field_time", lang=lang), now.strftime("%H:%M:%S")),
            ):
                success_embed.add_field(name=name, value=value, inline=True)

            await interaction.response.send_message(embed=success_embed, ephemeral=True)
            await upsert_daily_presence_log(bot, interaction.guild, guild_data, now.date())
