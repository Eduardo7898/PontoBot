from typing import TYPE_CHECKING, Literal

import discord
from discord import app_commands
from discord.ext import commands

if TYPE_CHECKING:
    from pontobot import PontoBot


class Sync(commands.Cog):
    """Cog responsável pela sincronização manual dos comandos de barra."""

    def __init__(self, bot: "PontoBot") -> None:
        self.bot = bot

    @app_commands.command(
        name="sync",
        description="Sincroniza os comandos de barra (Administrador ou Cargo Master).",
    )
    @app_commands.guild_only()
    @app_commands.describe(
        escopo="Sincronizar globalmente (limpa duplicados do servidor), limpar duplicados ou testar no servidor atual."
    )
    async def sync_commands(
        self,
        interaction: discord.Interaction,
        escopo: Literal["global", "limpar_duplicados", "servidor_atual"] = "global",
    ) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("Use em um servidor.", ephemeral=True)
            return

        if not await self.bot.has_access(interaction.user, interaction.guild):
            await interaction.response.send_message(
                "Você precisa ser Administrador ou ter o Cargo Master.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        try:
            if escopo == "servidor_atual":
                self.bot.tree.copy_global_to(guild=interaction.guild)
                synced = await self.bot.tree.sync(guild=interaction.guild)
                await interaction.followup.send(
                    f"✅ {len(synced)} comandos sincronizados neste servidor!"
                )
            elif escopo == "limpar_duplicados":
                self.bot.tree.clear_commands(guild=interaction.guild)
                await self.bot.tree.sync(guild=interaction.guild)
                await interaction.followup.send(
                    "🧹 Comandos duplicados deste servidor foram removidos! "
                    "Agora apenas os comandos globais serão exibidos."
                )
            else:
                self.bot.tree.clear_commands(guild=interaction.guild)
                await self.bot.tree.sync(guild=interaction.guild)
                synced = await self.bot.tree.sync()
                await interaction.followup.send(
                    f"🌐 {len(synced)} comandos sincronizados globalmente e duplicados do servidor limpos! "
                    "(Pode levar alguns minutos para propagar)."
                )
        except Exception as exc:
            await interaction.followup.send(f"❌ Falha ao sincronizar: {exc}")


async def setup(bot: "PontoBot") -> None:
    await bot.add_cog(Sync(bot))
