"""Cog do Sistema de Tickets, adaptado do ModBot."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from pontobot.utils.modules import get_guild_module_config, is_module_enabled, require_module_enabled

from .helpers import (
    has_support_role,
    parse_topic,
    record_ticket_claim,
    set_claimed_staff,
    sync_ranking_channel,
)
from .modals import PublishPanelModal
from .options import get_ticket_panel_color
from .views import TicketControls, TicketPanel

if TYPE_CHECKING:
    from pontobot import PontoBot


class Tickets(commands.Cog):
    """Gerencia abertura, atendimento, fechamento e ranking de tickets."""

    def __init__(self, bot: PontoBot) -> None:
        self.bot = bot
        self._claiming_channels: set[int] = set()
        self.bot.add_view(TicketPanel())
        self.bot.add_view(TicketControls(bot=bot))

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or not message.guild or not isinstance(message.channel, discord.TextChannel):
            return
        if not isinstance(message.author, discord.Member):
            return
        if not await is_module_enabled(message.guild.id, "tickets"):
            return
        opener_id, claimed_staff_id = parse_topic(message.channel.topic)
        if opener_id is None or claimed_staff_id is not None or message.author.id == opener_id:
            return
        if message.channel.id in self._claiming_channels:
            return

        config = await get_guild_module_config(message.guild.id)
        if has_support_role(message.author, config.ticket_support_role_id):
            self._claiming_channels.add(message.channel.id)
            try:
                await set_claimed_staff(message.channel, message.author)
                await record_ticket_claim(message.guild.id, message.author.id)
                embed = discord.Embed(
                    description=f"👮‍♂️ Ticket assumido automaticamente por {message.author.mention}.",
                    color=get_ticket_panel_color(message.guild.id),
                )
                await message.channel.send(embed=embed)
                await sync_ranking_channel(self.bot, message.guild.id)
            finally:
                self._claiming_channels.discard(message.channel.id)

    @app_commands.command(name="painel_ticket", description="Publica o painel customizado para abrir tickets.")
    @app_commands.guild_only()
    async def painel_ticket(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "tickets"):
            return
        if not await self.bot.has_access(interaction.user, interaction.guild):
            return await interaction.response.send_message("❌ Sem permissão.", ephemeral=True)
        await interaction.response.send_modal(PublishPanelModal(self, interaction.guild.id))
