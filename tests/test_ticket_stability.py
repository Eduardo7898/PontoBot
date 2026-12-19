"""Regression tests for ticket numbering and closing flow."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from pontobot.cogs.tickets import controls_view as ticket_controls
from pontobot.cogs.tickets import helpers as ticket_helpers
from pontobot.database.models import Ticket


@pytest.mark.asyncio
async def test_allocate_ticket_number_avoids_reuse_from_db(monkeypatch):
    monkeypatch.setattr(
        Ticket,
        "filter",
        MagicMock(
            return_value=MagicMock(
                order_by=MagicMock(
                    return_value=MagicMock(first=AsyncMock(return_value=SimpleNamespace(ticket_number=5)))
                )
            )
        ),
    )
    ch = MagicMock(spec=discord.CategoryChannel)
    ch.text_channels = []
    num = await ticket_helpers.allocate_ticket_number(123, ch)
    assert num == 6


@pytest.mark.asyncio
async def test_close_ticket_responds_before_find_staff(monkeypatch):
    call_order: list[str] = []

    async def fake_send_message(*args, **kwargs):
        call_order.append("send_message")

    async def fake_find_staff(*args, **kwargs):
        call_order.append("find_staff")
        return None

    async def empty_history(*args, **kwargs):
        if False:
            yield None

    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 9001
    channel.name = "ticket-0001"
    channel.topic = "Ticket #1 | Aberto por User (2020)"
    channel.history = empty_history
    channel.delete = AsyncMock()

    guild = MagicMock(spec=discord.Guild)
    guild.id = 900
    guild.name = "Guild"
    guild.get_channel = MagicMock(return_value=None)
    guild.get_member = MagicMock(return_value=None)

    user = MagicMock(spec=discord.Member)
    user.id = 3030
    user.mention = "<@3030>"

    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.user = user
    interaction.channel = channel
    interaction.client = MagicMock(spec=discord.Client)
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock(side_effect=fake_send_message)

    monkeypatch.setattr(ticket_controls, "require_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(ticket_controls, "find_staff", fake_find_staff)
    monkeypatch.setattr(
        ticket_controls,
        "get_guild_module_config",
        AsyncMock(return_value=MagicMock(ticket_log_channel_id=None, ticket_support_role_id=None)),
    )
    monkeypatch.setattr(Ticket, "filter", MagicMock(return_value=MagicMock(first=AsyncMock(return_value=None))))
    monkeypatch.setattr(ticket_controls.asyncio, "sleep", AsyncMock())

    controls = ticket_controls.TicketControls(bot=interaction.client, ticket_number=1)
    monkeypatch.setattr(controls, "_context", AsyncMock(return_value=(True, 2020, None)))

    await controls.close_ticket.callback(interaction)
    assert call_order[:2] == ["send_message", "find_staff"]
