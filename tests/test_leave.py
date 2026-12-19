"""Tests for the Discord member leave embed and independent leave visual configuration."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from pontobot.cogs.management.module_views import WelcomeConfigView
from pontobot.cogs.management.welcome_modal import DEFAULT_LEAVE_COLOR, DEFAULT_WELCOME_COLOR, LeaveVisualModal
from pontobot.cogs.welcome.cog import Welcome
from pontobot.utils.modules import (
    get_guild_module_config,
    invalidate_module_config_cache,
    update_guild_module_config,
)


def _make_member(
    *,
    guild_id: int = 1001,
    member_id: int = 555,
    bot: bool = False,
    joined_at: datetime | None = datetime(2025, 1, 15, 12, 0, tzinfo=UTC),
    channel: discord.TextChannel | None = None,
):
    guild = MagicMock(spec=discord.Guild)
    guild.id = guild_id
    guild.name = "Servidor Teste"
    guild.member_count = 42
    guild.icon = SimpleNamespace(url="https://cdn.example.com/icon.png")
    guild.get_channel.return_value = channel

    member = MagicMock(spec=discord.Member)
    member.id = member_id
    member.mention = f"<@{member_id}>"
    member.display_name = "UsuarioTeste"
    member.bot = bot
    member.created_at = datetime(2020, 5, 1, 10, 0, tzinfo=UTC)
    member.joined_at = joined_at
    member.display_avatar = SimpleNamespace(url="https://cdn.example.com/avatar.png")
    member.guild = guild
    return member


async def test_on_member_remove_sends_leave_embed_with_independent_config():
    invalidate_module_config_cache()
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()
    await update_guild_module_config(
        1001,
        mod_welcome_enabled=True,
        welcome_channel_id=10,
        leave_channel_id=20,
        welcome_embed_color=0x09FF00,
        welcome_banner_url="https://example.com/welcome.png",
        leave_embed_color=0x123456,
        leave_banner_url="https://example.com/leave.png",
    )

    cog = Welcome(bot=MagicMock())
    member = _make_member(guild_id=1001, member_id=777, bot=False, channel=channel)

    await cog.on_member_remove(member)

    channel.send.assert_awaited_once()
    kwargs = channel.send.call_args.kwargs
    assert "<@777>" in kwargs["content"]
    embed: discord.Embed = kwargs["embed"]
    assert embed.title == "「 S A Í D A 」"
    assert embed.color.value == 0x123456
    assert embed.author.name == "Servidor Teste"
    assert embed.author.icon_url == "https://cdn.example.com/icon.png"
    assert embed.image.url == "https://example.com/leave.png"
    assert embed.footer.text == "ID do Usuário: 777"
    assert embed.timestamp is not None
    assert "42" in embed.description
    assert "<@777>" in embed.description

    fields = {f.name: f.value for f in embed.fields}
    assert fields["👤 Usuário"] == "<@777>"
    assert fields["🆔 ID do Usuário"] == "`777`"
    assert "📅 Conta criada em" in fields
    assert "📥 Entrou no servidor em" in fields
    assert fields["🤖 Bot"] == "Não"


async def test_on_member_remove_handles_bot_and_missing_joined_at():
    invalidate_module_config_cache()
    channel = MagicMock(spec=discord.TextChannel)
    channel.send = AsyncMock()
    await update_guild_module_config(
        1002,
        mod_welcome_enabled=True,
        leave_channel_id=20,
    )

    cog = Welcome(bot=MagicMock())
    member = _make_member(guild_id=1002, member_id=888, bot=True, joined_at=None, channel=channel)

    await cog.on_member_remove(member)

    embed: discord.Embed = channel.send.call_args.kwargs["embed"]
    assert embed.color.value == DEFAULT_LEAVE_COLOR
    fields = {f.name: f.value for f in embed.fields}
    assert fields["🤖 Bot"] == "Sim"
    assert fields["📥 Entrou no servidor em"] == "Desconhecida"


async def test_leave_visual_modal_and_remove_button_are_independent_from_welcome():
    invalidate_module_config_cache()
    guild = MagicMock(spec=discord.Guild)
    guild.id = 1003
    guild.name = "Guild Config"

    await update_guild_module_config(
        1003,
        welcome_embed_color=0xABCDEF,
        welcome_banner_url="https://example.com/welcome.png",
    )

    view = WelcomeConfigView(cog=MagicMock(), owner_id=1, lang="pt-BR")
    modal = LeaveVisualModal(view, DEFAULT_LEAVE_COLOR, "")
    modal.color_input._value = "#FF00AA"
    modal.image_input._value = "https://example.com/custom-leave.png"

    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.response = MagicMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.send_message = AsyncMock()

    await modal.on_submit(interaction)

    cfg = await get_guild_module_config(1003)
    assert cfg.leave_embed_color == 0xFF00AA
    assert cfg.leave_banner_url == "https://example.com/custom-leave.png"
    assert cfg.welcome_embed_color == 0xABCDEF
    assert cfg.welcome_banner_url == "https://example.com/welcome.png"

    embed = await WelcomeConfigView.build_embed(guild)
    field_map = {f.name: f.value for f in embed.fields}
    assert f"#{DEFAULT_WELCOME_COLOR:06X}" not in field_map["Visual de Boas-vindas"]
    assert "#ABCDEF" in field_map["Visual de Boas-vindas"]
    assert "#FF00AA" in field_map["Visual de Saídas"]
    assert "https://example.com/custom-leave.png" in field_map["Visual de Saídas"]

    # Remove leave image via button without touching welcome banner
    await view.remove_leave_image.callback(interaction)
    cfg_after = await get_guild_module_config(1003)
    assert cfg_after.leave_banner_url == ""
    assert cfg_after.welcome_banner_url == "https://example.com/welcome.png"
