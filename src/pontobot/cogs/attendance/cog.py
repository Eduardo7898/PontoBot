# cogs/attendance/cog.py
import logging
from datetime import datetime
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from pontobot.utils.embeds import create_base_embed, send_error_embed, truncate_text
from pontobot.utils.modules import is_module_enabled, require_module_enabled

from .helpers import (
    filter_dates_by_period,
    first_time_guild_onboarding,
    get_period_label,
    parse_custom_date,
    post_offline_recovery_routine,
    process_general_report,
    process_individual_report,
)
from .migration import upsert_daily_presence_log
from .panel_view import PresencePanelView
from .runtime import get_daily_log_message_id, safe_zoneinfo

if TYPE_CHECKING:
    from pontobot import PontoBot

logger = logging.getLogger(__name__)


class Attendance(commands.Cog):
    """Cog responsible for managing user attendance records and synchronization."""

    def __init__(self, bot: "PontoBot"):
        self.bot = bot
        self.db = self.bot.db
        self.embed_colors = self.bot.embed_colors
        self._has_synced: bool = False
        self.bot.add_view(PresencePanelView())

    # -------------------------- Lifecycle Events --------------------------

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        """Executed ONLY when the bot starts up. Synchronizes past history for existing guilds."""
        if self._has_synced:
            return

        self._has_synced = True
        logger.info("🔄 Bot iniciado. Executando rotina de recuperação pós-offline...")
        for guild in self.bot.guilds:
            if not await is_module_enabled(guild.id, "presence"):
                continue
            if guild_data := await self.db.get_guild(guild.id):
                await post_offline_recovery_routine(self.bot, guild, guild_data)
                today = datetime.now(safe_zoneinfo(guild_data.timezone)).date()
                if get_daily_log_message_id(guild.id, today.isoformat()) is not None:
                    await upsert_daily_presence_log(self.bot, guild, guild_data, today)
        logger.info("✅ Varredura de sincronização inicial concluída.")

    @commands.Cog.listener()
    async def on_guild_setup(self, guild: discord.Guild) -> None:
        """Executed ONLY when a new guild completes /setup. Performs guild onboarding."""
        logger.info("⚡ Configuração inicial detectada para o servidor: %s (%s)", guild.name, guild.id)
        if guild_data := await self.db.get_guild(guild.id):
            await first_time_guild_onboarding(self.db, guild, guild_data)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        """Remove o registro do membro apenas da guilda de saída, preservando configurações e outros servidores."""
        await self.db.remove_member(member.guild.id, member.id)
        if not await is_module_enabled(member.guild.id, "presence"):
            return
        guild_data = await self.db.get_guild(member.guild.id)
        if not guild_data:
            return
        today = datetime.now(safe_zoneinfo(guild_data.timezone)).date()
        if get_daily_log_message_id(member.guild.id, today.isoformat()) is not None:
            await upsert_daily_presence_log(self.bot, member.guild, guild_data, today)

    # -------------------------- Commands --------------------------

    async def period_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        """Provides dynamic suggestions for the period argument."""
        options = [
            app_commands.Choice(name="Histórico Completo", value="all"),
            app_commands.Choice(name="Hoje", value="today"),
            app_commands.Choice(name="Últimos 7 dias", value="7days"),
            app_commands.Choice(name="Últimos 30 dias", value="30days"),
        ]
        return [op for op in options if current.lower() in op.name.lower() or current.lower() in op.value.lower()][:25]

    @app_commands.command(
        name="attendance",
        description="Visualiza registros de presença e relatórios filtrados por usuário, período ou visão geral.",
    )
    @app_commands.describe(
        user="Selecione um usuário específico (Opcional).",
        period="Escolha um período da lista ou digite uma data no formato DD/MM/AAAA.",
    )
    @app_commands.autocomplete(period=period_autocomplete)
    @app_commands.checks.cooldown(1, 5)
    async def attendance(
        self, interaction: discord.Interaction, user: discord.Member | None = None, period: str = "all"
    ) -> None:
        """Slash command processor for tracking analytics outputs."""
        if not await require_module_enabled(interaction, "presence"):
            return
        guild_data = await self.db.get_guild(interaction.guild.id)
        if not guild_data:
            return await interaction.response.send_message(
                "⚠️ Este servidor ainda não foi configurado.", ephemeral=True
            )

        is_ephemeral = user is not None

        if not await self.bot.has_access(interaction.user, interaction.guild) and interaction.user != user:
            role = interaction.guild.get_role(guild_data.master_role_id) if guild_data else None
            role_name = role.name if role else "Master"
            desc = f"Você precisa do cargo `{role_name}` para realizar esta ação."
            return await send_error_embed(self.embed_colors, interaction, "⛔ Permissão Negada", desc)

        tz = safe_zoneinfo(guild_data.timezone)

        if period in ["all", "today", "7days", "30days"]:
            label_period = get_period_label(period)
            target_dates = filter_dates_by_period(period, tz)
        else:
            validated_date = parse_custom_date(period)
            if not validated_date:
                desc = "Por favor, use o formato padrão de data: **DD/MM/AAAA**.\n*Exemplo: 23/06/2026*"
                return await send_error_embed(
                    self.embed_colors, interaction, "❌ Formato de Data Inválido", desc
                )

            if validated_date > datetime.now(tz).date():
                return await send_error_embed(
                    self.embed_colors,
                    interaction,
                    "⏳ Data Futura",
                    "Você não pode consultar estatísticas de presença para datas futuras.",
                    "warning",
                )

            period = "custom"
            date_fmt = validated_date.strftime("%d/%m/%Y")
            label_period = get_period_label("custom", date_str=date_fmt)
            target_dates = [validated_date]

        await interaction.response.defer(ephemeral=is_ephemeral)

        if user is None:
            await process_general_report(self, interaction, label_period, period, target_dates, guild_data)
        else:
            await process_individual_report(self, interaction, user, label_period, period, target_dates)

    @app_commands.command(name="ranking", description="Exibe a classificação geral de presença dos membros.")
    @app_commands.checks.cooldown(1, 5)
    async def ranking(self, interaction: discord.Interaction) -> None:
        if not await require_module_enabled(interaction, "presence"):
            return
        await interaction.response.defer(ephemeral=True)

        leaderboard = await self.db.get_ranking(interaction.guild.id)
        embed = create_base_embed(
            self.embed_colors,
            "🏆 Quadro de Honra — Ranking de Presença",
            "Lista dos membros mais engajados no registro de ponto.",
            "success",
        )

        podium_emojis = {1: "🥇", 2: "🥈", 3: "🥉"}
        ranking_lines = [
            f"{podium_emojis.get(pos, '🔹')} `{pos:02d}#` **{nick}** — `{qty} pontos registrados`"
            for pos, (nick, qty) in enumerate(leaderboard, start=1)
        ]
        ranking_text = "\n".join(ranking_lines) if ranking_lines else "*Nenhum dado registrado ainda.*"

        embed.add_field(name="Posição no Ranking", value=truncate_text(ranking_text), inline=False)
        embed.set_footer(text="Atualizado em tempo real")
        await interaction.followup.send(embed=embed, ephemeral=True)
