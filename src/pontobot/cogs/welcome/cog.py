"""Cog de Boas-vindas e Saídas, adaptado do ModBot."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from pontobot.utils.modules import get_guild_module_config, is_module_enabled

if TYPE_CHECKING:
    from pontobot import PontoBot

DEFAULT_WELCOME_COLOR = 0x09FF00
DEFAULT_LEAVE_COLOR = 0xE74C3C


class Welcome(commands.Cog):
    """Envia mensagens automáticas de entrada e saída de membros."""

    def __init__(self, bot: PontoBot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if member.bot or not await is_module_enabled(member.guild.id, "welcome"):
            return
        config = await get_guild_module_config(member.guild.id)
        channel = member.guild.get_channel(config.welcome_channel_id) if config.welcome_channel_id else None
        if not isinstance(channel, discord.TextChannel):
            return

        color = config.welcome_embed_color if config.welcome_embed_color is not None else DEFAULT_WELCOME_COLOR
        member_count = member.guild.member_count or "?"

        embed = discord.Embed(
            title="「 B E M - V I N D O 」",
            description=f"**{member.mention}** entrou no servidor! 🎉\n📊 Agora somos **{member_count}** membros.",
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        embed.set_author(name=member.guild.name, icon_url=member.guild.icon.url if member.guild.icon else None)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="👤 Usuário", value=member.mention, inline=True)
        embed.add_field(
            name="📅 Conta criada em",
            value=discord.utils.format_dt(member.created_at, style="D"),
            inline=True,
        )
        embed.add_field(name="🤖 Bot", value="Não", inline=True)
        if config.welcome_banner_url:
            embed.set_image(url=config.welcome_banner_url)
        embed.set_footer(text=f"ID do Usuário: {member.id}")

        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await channel.send(
                content=f"🎉 Seja bem-vindo(a), {member.mention}!",
                embed=embed,
                allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False),
            )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        if not await is_module_enabled(member.guild.id, "welcome"):
            return
        config = await get_guild_module_config(member.guild.id)
        channel = member.guild.get_channel(config.leave_channel_id) if config.leave_channel_id else None
        if not isinstance(channel, discord.TextChannel):
            return

        color = config.leave_embed_color if config.leave_embed_color is not None else DEFAULT_LEAVE_COLOR
        member_count = member.guild.member_count or "?"
        joined_val = discord.utils.format_dt(member.joined_at, style="D") if member.joined_at else "Desconhecida"

        embed = discord.Embed(
            title="「 S A Í D A 」",
            description=f"**{member.mention}** saiu do servidor.\n📊 Agora somos **{member_count}** membros.",
            color=color,
            timestamp=discord.utils.utcnow(),
        )
        embed.set_author(name=member.guild.name, icon_url=member.guild.icon.url if member.guild.icon else None)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="👤 Usuário", value=member.mention, inline=True)
        embed.add_field(name="🆔 ID do Usuário", value=f"`{member.id}`", inline=True)
        embed.add_field(
            name="📅 Conta criada em",
            value=discord.utils.format_dt(member.created_at, style="D"),
            inline=True,
        )
        embed.add_field(name="📥 Entrou no servidor em", value=joined_val, inline=True)
        embed.add_field(name="🤖 Bot", value="Sim" if member.bot else "Não", inline=True)
        if config.leave_banner_url:
            embed.set_image(url=config.leave_banner_url)
        embed.set_footer(text=f"ID do Usuário: {member.id}")

        with contextlib.suppress(discord.Forbidden, discord.HTTPException):
            await channel.send(
                content=f"👋 {member.mention} saiu do servidor.",
                embed=embed,
                allowed_mentions=discord.AllowedMentions(users=True, roles=False, everyone=False),
            )
