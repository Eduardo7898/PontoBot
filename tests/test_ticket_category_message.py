"""Tests for per-category ticket open message customization."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from pontobot.cogs.management.ticket_category_modal import TicketCategoryMessageModal
from pontobot.cogs.management.ticket_modal import TicketOptionsManagerView
from pontobot.cogs.tickets import helpers as ticket_helpers
from pontobot.cogs.tickets.options import get_ticket_options, get_ticket_panel_color, save_ticket_options


@pytest.fixture(autouse=True)
def isolated_runtime_file(tmp_path, monkeypatch):
    runtime_file = tmp_path / "ticket_panel_runtime.json"
    monkeypatch.setattr(ticket_helpers, "RUNTIME_CONFIG_FILE", runtime_file)
    monkeypatch.setattr(ticket_helpers, "_RUNTIME_CACHE", None)
    yield


def test_build_ticket_open_embed_uses_custom_or_default_message():
    user = MagicMock(spec=discord.Member)
    user.id = 123456789
    user.mention = "<@123456789>"
    user.display_avatar = None
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    default_embed = ticket_helpers.build_ticket_open_embed(user, 1, "Dúvidas", "❓", now)
    assert "Descreva seu problema detalhadamente." in (default_embed.description or "")

    custom_embed = ticket_helpers.build_ticket_open_embed(
        user, 2, "Parcerias", "🤝", now, custom_message="Envie o convite e informações do servidor.", color=0x3498DB
    )
    assert "Envie o convite e informações do servidor." in (custom_embed.description or "")
    assert "Descreva seu problema detalhadamente." not in (custom_embed.description or "")
    assert custom_embed.color is not None and custom_embed.color.value == 0x3498DB


def test_get_ticket_panel_color_per_guild():
    assert get_ticket_panel_color(777) == ticket_helpers.PANEL_COLOR
    ticket_helpers.save_runtime_settings(777, panel_color=0xE74C3C)
    assert get_ticket_panel_color(777) == 0xE74C3C
    assert get_ticket_panel_color(778) == ticket_helpers.PANEL_COLOR


def test_ticket_options_preserves_ticket_message_per_guild():
    guild_id = 999
    opts = get_ticket_options(guild_id)
    opts[0]["ticket_message"] = "Mensagem personalizada de dúvidas"
    save_ticket_options(guild_id, opts)

    ticket_helpers._RUNTIME_CACHE = None
    reloaded = get_ticket_options(guild_id)
    assert reloaded[0]["ticket_message"] == "Mensagem personalizada de dúvidas"

    other_guild = get_ticket_options(1000)
    assert other_guild[0].get("ticket_message", "") == ""


@pytest.mark.asyncio
async def test_manager_view_has_personalizar_mensagem_button_and_modal_saves():
    guild = MagicMock(spec=discord.Guild)
    guild.id = 42
    guild.name = "Servidor Teste"

    parent_view = MagicMock()
    view = TicketOptionsManagerView(parent_view=parent_view, owner_id=100, guild_id=guild.id)

    labels = [item.label for item in view.children if isinstance(item, discord.ui.Button)]
    assert "Personalizar mensagem" in labels

    current = next(o for o in get_ticket_options(guild.id) if o["value"] == view.selected_value)
    modal = TicketCategoryMessageModal(view, existing=current)
    modal.message_input._value = "Informe seu nick e motivo do contato."

    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.response = MagicMock()
    interaction.response.edit_message = AsyncMock()

    await modal.on_submit(interaction)

    updated = next(o for o in get_ticket_options(guild.id) if o["value"] == view.selected_value)
    assert updated["ticket_message"] == "Informe seu nick e motivo do contato."
    interaction.response.edit_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_close_ticket_dm_and_log_use_panel_color(monkeypatch):
    guild_id = 888
    ticket_helpers.save_runtime_settings(guild_id, panel_color=0x9B59B6)

    async def empty_history(*args, **kwargs):
        if False:
            yield None

    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 1010
    channel.name = "ticket-0001"
    channel.topic = "Ticket #1 | Aberto por User (2020)"
    channel.history = empty_history
    channel.delete = AsyncMock()

    log_ch = MagicMock(spec=discord.TextChannel)
    log_ch.send = AsyncMock()

    opener = MagicMock(spec=discord.Member)
    opener.id = 2020
    opener.send = AsyncMock()

    guild = MagicMock(spec=discord.Guild)
    guild.id = guild_id
    guild.name = "Servidor DM"
    guild.get_channel = MagicMock(return_value=log_ch)
    guild.get_member = MagicMock(return_value=opener)

    user = MagicMock(spec=discord.Member)
    user.id = 3030
    user.mention = "<@3030>"

    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.user = user
    interaction.channel = channel
    interaction.client = MagicMock(spec=discord.Client)
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()

    from pontobot.cogs.tickets import controls_view as ticket_controls

    monkeypatch.setattr(ticket_controls, "require_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(ticket_controls, "find_staff", AsyncMock(return_value=None))
    monkeypatch.setattr(
        ticket_controls,
        "get_guild_module_config",
        AsyncMock(return_value=MagicMock(ticket_log_channel_id=555, ticket_support_role_id=None)),
    )
    monkeypatch.setattr(
        ticket_controls.Ticket, "filter", MagicMock(return_value=MagicMock(first=AsyncMock(return_value=None)))
    )
    monkeypatch.setattr(ticket_controls.asyncio, "sleep", AsyncMock())

    controls = ticket_controls.TicketControls(bot=interaction.client, ticket_number=1)
    monkeypatch.setattr(controls, "_context", AsyncMock(return_value=(True, opener.id, None)))

    await controls.close_ticket.callback(interaction)

    opener.send.assert_awaited_once()
    dm_view = opener.send.call_args.kwargs["view"]
    assert isinstance(dm_view, ticket_controls.TicketRatingView)
    container = next(i for i in dm_view.children if isinstance(i, discord.ui.Container))
    assert container.accent_color == 0x9B59B6
    displays = [i.content for i in container.children if isinstance(i, discord.ui.TextDisplay)]
    assert any(d.startswith("-# Sistema de avaliação • Servidor DM • ") for d in displays)

    log_ch.send.assert_awaited_once()
    log_embed = log_ch.send.call_args.kwargs["embed"]
    assert log_embed.color is not None and log_embed.color.value == 0x9B59B6
