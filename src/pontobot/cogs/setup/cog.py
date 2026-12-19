# cogs/setup/cog.py
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from .views import ReconfigureConfirmationView, SetupWizardView

if TYPE_CHECKING:
    from pontobot import PontoBot


class Setup(commands.Cog):
    def __init__(self, bot: "PontoBot"):
        self.bot = bot

    @app_commands.command(
        name="setup_pontobot",
        description="Configura o PontoBot no seu servidor.",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def setup(self, interaction: discord.Interaction):
        """Initializes the bot configuration."""
        guild_data = await self.bot.db.get_guild(interaction.guild.id)
        if guild_data:
            view = ReconfigureConfirmationView(self.bot, author_id=interaction.user.id)
            await interaction.response.send_message(
                "⚙️ **Este servidor já está configurado.**\n"
                "Deseja reconfigurar o PontoBot? Isso sobrescreverá a sua configuração existente.",
                view=view,
                ephemeral=True,
            )
            return

        view = SetupWizardView(self.bot, author_id=interaction.user.id)
        await interaction.response.send_message(
            "Vamos configurar o PontoBot! Primeiro, selecione o **Cargo Master** (o cargo que gerenciará o sistema).",
            view=view,
            ephemeral=True,
        )
