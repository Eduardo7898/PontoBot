"""Regression tests for stability, cache, security, ticket, and recruitment fixes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from pontobot.bot import PontoBot
from pontobot.cogs.attendance.helpers import sync_offline_checkins
from pontobot.cogs.recruitment.cog import Recruitment
from pontobot.cogs.security.cog import Security
from pontobot.cogs.tickets import helpers as ticket_helpers
from pontobot.cogs.tickets import views as ticket_views
from pontobot.database.manager import DatabaseManager
from pontobot.database.models import Ticket


@pytest.mark.asyncio
async def test_invalidate_guild_cache_clears_only_target_guild():
    db = DatabaseManager(":memory:")
    db._guild_cache[1] = MagicMock()
    db._guild_cache[2] = MagicMock()

    db.invalidate_guild_cache(1)
    assert 1 not in db._guild_cache
    assert 2 in db._guild_cache


@pytest.mark.asyncio
async def test_allocate_ticket_number_avoids_reuse_from_db(monkeypatch):
    monkeypatch.setattr(
        Ticket,
        "filter",
        MagicMock(return_value=MagicMock(order_by=MagicMock(return_value=MagicMock(first=AsyncMock(return_value=SimpleNamespace(ticket_number=5)))))),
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

    monkeypatch.setattr(ticket_views, "require_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(ticket_views, "find_staff", fake_find_staff)
    monkeypatch.setattr(
        ticket_views,
        "get_guild_module_config",
        AsyncMock(return_value=MagicMock(ticket_log_channel_id=None, ticket_support_role_id=None)),
    )
    monkeypatch.setattr(Ticket, "filter", MagicMock(return_value=MagicMock(first=AsyncMock(return_value=None))))
    monkeypatch.setattr(ticket_views.asyncio, "sleep", AsyncMock())

    controls = ticket_views.TicketControls(bot=interaction.client, ticket_number=1)
    monkeypatch.setattr(controls, "_context", AsyncMock(return_value=(True, 2020, None)))

    await controls.close_ticket.callback(interaction)
    assert call_order[:2] == ["send_message", "find_staff"]


@pytest.mark.asyncio
async def test_antiraid_strip_roles_preserves_managed_and_higher_roles(monkeypatch):
    everyone = MagicMock(spec=discord.Role, id=1)
    everyone.is_default.return_value = True
    everyone.managed = False

    booster = MagicMock(spec=discord.Role, id=2)
    booster.is_default.return_value = False
    booster.managed = True

    normal = MagicMock(spec=discord.Role, id=3)
    normal.is_default.return_value = False
    normal.managed = False
    normal.__ge__ = lambda self, other: False

    top_role = MagicMock(spec=discord.Role, id=10)
    bot_me = MagicMock(spec=discord.Member)
    bot_me.guild_permissions = MagicMock(kick_members=True, manage_roles=True)
    bot_me.top_role = top_role

    adder = MagicMock(spec=discord.Member)
    adder.id = 555
    adder.bot = False
    adder.roles = [everyone, booster, normal]
    adder.edit = AsyncMock()

    bot_member = MagicMock(spec=discord.Member)
    bot_member.id = 999
    bot_member.bot = True
    bot_member.name = "EvilBot"
    bot_member.kick = AsyncMock()

    entry = SimpleNamespace(target=SimpleNamespace(id=999), created_at=datetime.now(UTC), user=adder)

    async def fake_audit_logs(**kwargs):
        yield entry

    guild = MagicMock(spec=discord.Guild)
    guild.id = 100
    guild.owner_id = 1
    guild.me = bot_me
    guild.audit_logs = fake_audit_logs
    guild.get_channel = MagicMock(return_value=None)
    bot_member.guild = guild

    bot = MagicMock()
    bot.db = MagicMock()
    bot.db.get_guild = AsyncMock(return_value=None)

    cog = Security(bot)
    monkeypatch.setattr("pontobot.cogs.security.cog.is_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(
        "pontobot.cogs.security.cog.get_guild_module_config",
        AsyncMock(
            return_value=SimpleNamespace(
                raid_protection_enabled=True, antiraid_punish_mode="strip_roles", antiraid_channel_id=None
            )
        ),
    )

    await cog.on_member_join(bot_member)
    adder.edit.assert_awaited_once()
    kept_roles = adder.edit.call_args.kwargs["roles"]
    assert everyone in kept_roles
    assert booster in kept_roles
    assert normal not in kept_roles


@pytest.mark.asyncio
async def test_reset_form_equipe_ignores_non_recruitment_form_channels(monkeypatch):
    unrelated = MagicMock(spec=discord.TextChannel)
    unrelated.name = "form-sugestoes"
    unrelated.category_id = 999
    unrelated.topic = None
    unrelated.delete = AsyncMock()

    form_ch = MagicMock(spec=discord.TextChannel)
    form_ch.name = "form-joao"
    form_ch.category_id = 500
    form_ch.topic = "Formulário de recrutamento | 123"
    form_ch.delete = AsyncMock()

    guild = MagicMock(spec=discord.Guild)
    guild.id = 10
    guild.text_channels = [unrelated, form_ch]

    user = MagicMock(spec=discord.Member)
    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.user = user
    interaction.response = MagicMock(defer=AsyncMock())
    interaction.followup = MagicMock(send=AsyncMock())

    bot = MagicMock()
    bot.has_access = AsyncMock(return_value=True)
    cog = Recruitment(bot)

    monkeypatch.setattr("pontobot.cogs.recruitment.cog.require_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr("pontobot.cogs.recruitment.cog.clear_all_candidate_statuses", MagicMock())
    monkeypatch.setattr(
        "pontobot.cogs.recruitment.cog.get_guild_module_config",
        AsyncMock(return_value=SimpleNamespace(recruitment_form_category_id=500)),
    )

    await cog.reset_form_equipe.callback(cog, interaction)
    unrelated.delete.assert_not_awaited()
    form_ch.delete.assert_awaited_once()


@pytest.mark.asyncio
async def test_sync_offline_checkins_accepts_checkin_alias():
    now = datetime.now(UTC)
    msg = MagicMock()
    msg.author = MagicMock(id=42, bot=False, name="user", display_name="User", mention="<@42>")
    msg.content = "!checkin"
    msg.created_at = now

    async def fake_history(**kwargs):
        yield msg

    channel = MagicMock(spec=discord.TextChannel)
    channel.history = fake_history
    channel.send = AsyncMock()

    bot = MagicMock()
    bot.embed_colors = {"info": 0x3498DB}
    bot.db = MagicMock()
    bot.db.get_last_verification = AsyncMock(return_value=now - timedelta(hours=1))
    bot.db.ensure_member = AsyncMock(return_value=MagicMock())
    bot.db.register_attendance = AsyncMock(return_value=True)
    bot.db.set_last_verification = AsyncMock()

    guild = MagicMock(spec=discord.Guild, id=1)
    guild_data = SimpleNamespace(timezone="UTC", language="pt-br")

    await sync_offline_checkins(bot, guild, channel, {42}, guild_data)
    bot.db.register_attendance.assert_awaited_once()


@pytest.mark.asyncio
async def test_rotate_presence_survives_http_exception(monkeypatch):
    bot = PontoBot(db_path=":memory:")
    bot.change_presence = AsyncMock(side_effect=discord.HTTPException(MagicMock(status=500), "err"))
    monkeypatch.setattr(bot, "get_guild", MagicMock(return_value=None))
    await bot.rotate_presence()
