"""Tests for BotaoCandidatarEquipe approved role check in recruitment."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from pontobot.cogs.recruitment import views as rec_views


def _make_interaction(guild: discord.Guild, member: discord.Member) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.user = member
    interaction.client = MagicMock()
    interaction.client.get_cog = MagicMock(return_value=None)
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.mark.asyncio
async def test_candidate_blocked_when_has_approved_role(monkeypatch):
    approved_role = MagicMock(spec=discord.Role, id=111)
    member = MagicMock(spec=discord.Member)
    member.id = 500
    member.name = "candidato"
    member.roles = [approved_role]

    guild = MagicMock(spec=discord.Guild)
    guild.id = 10

    interaction = _make_interaction(guild, member)
    btn = rec_views.BotaoCandidatarEquipe()

    monkeypatch.setattr(rec_views, "require_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(rec_views, "is_recruitment_form_open", MagicMock(return_value=True))
    monkeypatch.setattr(
        rec_views,
        "get_guild_module_config",
        AsyncMock(
            return_value=SimpleNamespace(
                recruitment_approved_role_id=111,
                recruitment_team_role_id=222,
                recruitment_form_category_id=None,
            )
        ),
    )

    await btn.callback(interaction)
    interaction.response.send_message.assert_awaited_once_with("Você já foi recrutado", ephemeral=True)
    interaction.response.defer.assert_not_awaited()


@pytest.mark.asyncio
async def test_candidate_allowed_when_no_longer_has_approved_role(monkeypatch):
    evaluator_role = MagicMock(spec=discord.Role, id=222)
    member = MagicMock(spec=discord.Member)
    member.id = 501
    member.name = "exmembro"
    member.roles = [evaluator_role]

    created_channel = MagicMock(spec=discord.TextChannel)
    created_channel.mention = "<#999>"

    guild = MagicMock(spec=discord.Guild)
    guild.id = 10
    guild.default_role = MagicMock(spec=discord.Role)
    guild.me = MagicMock(spec=discord.Member)
    guild.text_channels = []
    guild.get_channel = MagicMock(return_value=None)
    guild.create_text_channel = AsyncMock(return_value=created_channel)

    interaction = _make_interaction(guild, member)
    btn = rec_views.BotaoCandidatarEquipe()

    monkeypatch.setattr(rec_views, "require_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(rec_views, "is_recruitment_form_open", MagicMock(return_value=True))
    monkeypatch.setattr(
        rec_views,
        "get_guild_module_config",
        AsyncMock(
            return_value=SimpleNamespace(
                recruitment_approved_role_id=111,
                recruitment_team_role_id=222,
                recruitment_form_category_id=None,
            )
        ),
    )
    monkeypatch.setattr(rec_views, "get_candidate_status_lists", MagicMock(return_value=([], [])))
    rec_views.formularios_ativos.discard(member.id)

    await btn.callback(interaction)
    guild.create_text_channel.assert_awaited_once()
    interaction.followup.send.assert_awaited_once()
    rec_views.formularios_ativos.discard(member.id)
