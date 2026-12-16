"""Tests for PresencePanelView (register + clock-in), migration, and management panel."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from pontobot.cogs.attendance import migration as migration_mod
from pontobot.cogs.attendance import panel_view as panel_mod
from pontobot.cogs.attendance import runtime as runtime_mod
from pontobot.cogs.management import presence_view as mgmt_presence


@pytest.fixture(autouse=True)
def isolated_presence_runtime(tmp_path, monkeypatch):
    rt_file = tmp_path / "presence_runtime.json"
    monkeypatch.setattr(runtime_mod, "PRESENCE_RUNTIME_FILE", rt_file)
    monkeypatch.setattr(runtime_mod, "_RUNTIME_CACHE", None)
    monkeypatch.setattr(runtime_mod, "_RUNTIME_CACHE_PATH", None)
    yield


def _make_interaction(guild: discord.Guild, member: discord.Member, db: MagicMock) -> MagicMock:
    interaction = MagicMock(spec=discord.Interaction)
    interaction.guild = guild
    interaction.user = member
    interaction.locale = discord.Locale.brazil_portuguese
    interaction.client = MagicMock()
    interaction.client.db = db
    interaction.client.embed_colors = {"success": 0x2ECC71, "warning": 0xF1C40F}
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    return interaction


@pytest.mark.asyncio
async def test_register_button_warns_if_already_registered(monkeypatch):
    monkeypatch.setattr(panel_mod, "require_module_enabled", AsyncMock(return_value=True))
    db = MagicMock()
    db.get_guild = AsyncMock(return_value=SimpleNamespace(timezone="America/Sao_Paulo", language="pt-br"))
    db.get_member = AsyncMock(return_value=SimpleNamespace(registered_at=date(2026, 1, 10)))
    db.ensure_member = AsyncMock()

    guild = MagicMock(spec=discord.Guild, id=1, name="Guild")
    member = MagicMock(spec=discord.Member, id=10, name="user", display_name="User", mention="<@10>")
    interaction = _make_interaction(guild, member, db)

    view = panel_mod.PresencePanelView("Guild", accent_color=0x5865F2)
    await view.on_register(interaction)

    db.ensure_member.assert_not_awaited()
    msg = interaction.response.send_message.call_args.args[0]
    assert "já está registrado" in msg


@pytest.mark.asyncio
async def test_register_button_registers_new_member(monkeypatch):
    monkeypatch.setattr(panel_mod, "require_module_enabled", AsyncMock(return_value=True))
    upsert_log = AsyncMock()
    monkeypatch.setattr(panel_mod, "upsert_daily_presence_log", upsert_log)
    db = MagicMock()
    db.get_guild = AsyncMock(return_value=SimpleNamespace(timezone="America/Sao_Paulo", language="pt-br"))
    db.get_member = AsyncMock(return_value=None)
    db.ensure_member = AsyncMock()

    guild = MagicMock(spec=discord.Guild, id=1, name="Guild")
    member = MagicMock(spec=discord.Member, id=10, name="user", display_name="User", mention="<@10>")
    interaction = _make_interaction(guild, member, db)

    view = panel_mod.PresencePanelView("Guild", accent_color=0x5865F2)
    await view.on_register(interaction)

    db.ensure_member.assert_awaited_once()
    upsert_log.assert_awaited_once()
    msg = interaction.response.send_message.call_args.args[0]
    assert "Cadastro realizado com sucesso" in msg


@pytest.mark.asyncio
async def test_clock_in_requires_registration_and_records_attendance(monkeypatch):
    monkeypatch.setattr(panel_mod, "require_module_enabled", AsyncMock(return_value=True))
    upsert_log = AsyncMock()
    monkeypatch.setattr(panel_mod, "upsert_daily_presence_log", upsert_log)
    db = MagicMock()
    db.get_guild = AsyncMock(return_value=SimpleNamespace(timezone="UTC", language="pt-br"))
    db.get_member = AsyncMock(return_value=None)

    guild = MagicMock(spec=discord.Guild, id=1, name="Guild")
    member = MagicMock(
        spec=discord.Member,
        id=10,
        name="user",
        display_name="User",
        mention="<@10>",
        display_avatar=SimpleNamespace(url="https://example.com/a.png"),
    )
    interaction = _make_interaction(guild, member, db)

    view = panel_mod.PresencePanelView("Guild", accent_color=0x5865F2)
    await view.on_clock_in(interaction)
    assert "ainda não está registrado" in interaction.response.send_message.call_args.args[0]

    # Now registered
    db.get_member = AsyncMock(return_value=SimpleNamespace(registered_at=date(2026, 1, 10)))
    db.ensure_member = AsyncMock(return_value=MagicMock())
    db.register_attendance = AsyncMock(return_value=True)
    db.set_last_verification = AsyncMock()
    interaction.response.send_message.reset_mock()

    await view.on_clock_in(interaction)
    db.register_attendance.assert_awaited_once()
    assert interaction.response.send_message.call_args.kwargs["ephemeral"] is True
    assert "embed" in interaction.response.send_message.call_args.kwargs


@pytest.mark.asyncio
async def test_migrate_guild_attendance_history_recovers_legacy_messages(monkeypatch):
    now = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    msg1 = MagicMock(author=MagicMock(id=50, bot=False, name="u1", display_name="U1"), content="!ponto", created_at=now)
    msg2 = MagicMock(
        author=MagicMock(id=51, bot=False, name="u2", display_name="U2"), content="!checkin", created_at=now
    )

    async def fake_history(**kwargs):
        yield msg1
        yield msg2

    channel = MagicMock(spec=discord.TextChannel)
    channel.history = fake_history

    guild = MagicMock(spec=discord.Guild, id=1)
    guild.members = [SimpleNamespace(id=50), SimpleNamespace(id=51)]
    guild.get_channel = MagicMock(return_value=channel)

    bot = MagicMock()
    bot.db = MagicMock()
    bot.db.ensure_member = AsyncMock(return_value=MagicMock())
    bot.db.register_attendance = AsyncMock(side_effect=[True, False])
    bot.db.set_last_verification = AsyncMock()

    monkeypatch.setattr(
        migration_mod.Attendance, "filter", MagicMock(return_value=MagicMock(count=AsyncMock(return_value=5)))
    )
    monkeypatch.setattr(
        migration_mod.Member, "filter", MagicMock(return_value=MagicMock(count=AsyncMock(return_value=2)))
    )

    guild_data = SimpleNamespace(clock_channel_id=100, timezone="UTC")
    total_members, existing_records, recovered = await migration_mod.migrate_guild_attendance_history(bot, guild, guild_data)
    assert (total_members, existing_records, recovered) == (2, 5, 1)


@pytest.mark.asyncio
async def test_presence_config_view_send_panel(monkeypatch):
    ch = MagicMock(spec=discord.TextChannel, mention="<#100>", send=AsyncMock())
    guild = MagicMock(spec=discord.Guild, id=1, name="Guild", get_channel=MagicMock(return_value=ch))
    inter = MagicMock(spec=discord.Interaction, guild=guild, response=MagicMock(send_message=AsyncMock()))
    monkeypatch.setattr(mgmt_presence.Guild, "get_or_none", AsyncMock(return_value=SimpleNamespace(clock_channel_id=100)))

    view = mgmt_presence.PresenceConfigView(MagicMock(), owner_id=99, lang="pt-br")
    await view.send_panel.callback(inter)

    ch.send.assert_awaited_once()
    assert isinstance(ch.send.call_args.kwargs["view"], panel_mod.PresencePanelView)
    inter.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_presence_color_applies_to_panel_and_v2_log_container():
    log_ch = MagicMock(spec=discord.TextChannel)
    log_ch.send = AsyncMock(side_effect=[SimpleNamespace(id=1001), SimpleNamespace(id=1002)])

    guild = MagicMock(spec=discord.Guild, id=77, name="Guild 77")
    guild.get_channel = MagicMock(return_value=log_ch)

    runtime_mod.save_presence_runtime(guild.id, log_channel_id=321, panel_color=0x1ABC9C)

    panel = panel_mod.PresencePanelView.for_guild(guild)
    panel_container = next(i for i in panel.children if isinstance(i, discord.ui.Container))
    assert panel_container.accent_color == 0x1ABC9C

    await runtime_mod.send_presence_log(
        guild,
        "⏰ Ponto Registrado",
        "👤 **Membro:** <@10>\n📊 **Presenças hoje:** `4`",
        unix_ts=1700000000,
    )
    log_ch.send.assert_awaited_once()
    log_view = log_ch.send.call_args.kwargs["view"]
    assert isinstance(log_view, runtime_mod.PresenceLogView)
    log_container = next(i for i in log_view.children if isinstance(i, discord.ui.Container))
    assert log_container.accent_color == 0x1ABC9C


@pytest.mark.asyncio
async def test_send_migrated_daily_presence_logs_sends_per_day_v2_containers():
    log_ch = MagicMock(spec=discord.TextChannel)
    log_ch.send = AsyncMock(side_effect=[SimpleNamespace(id=1001), SimpleNamespace(id=1002)])

    guild = MagicMock(spec=discord.Guild, id=88, name="Guild 88")
    guild.get_channel = MagicMock(return_value=log_ch)
    guild.get_member = MagicMock(return_value=None)

    runtime_mod.save_presence_runtime(guild.id, log_channel_id=444, panel_color=0xE67E22)

    m1 = SimpleNamespace(user=SimpleNamespace(user_id=101), registered_at=date(2026, 12, 1))
    m2 = SimpleNamespace(user=SimpleNamespace(user_id=102), registered_at=date(2026, 12, 1))
    d1 = date(2026, 12, 1)
    d2 = date(2026, 12, 2)

    bot = MagicMock()
    bot.db = MagicMock()
    bot.db.get_guild_members = AsyncMock(return_value=[m1, m2])
    bot.db.get_attendance_for_period = AsyncMock(
        return_value={
            d1: {101: datetime(2026, 12, 1, 9, 0, tzinfo=UTC)},
            d2: {101: datetime(2026, 12, 2, 9, 15, tzinfo=UTC), 102: datetime(2026, 12, 2, 9, 20, tzinfo=UTC)},
        }
    )

    guild_data = SimpleNamespace(timezone="UTC", special_role_id=None)
    sent = await migration_mod.send_migrated_daily_presence_logs(bot, guild, guild_data)

    assert sent == 2
    assert log_ch.send.await_count == 2
    first_view = log_ch.send.call_args_list[0].kwargs["view"]
    container = next(i for i in first_view.children if isinstance(i, discord.ui.Container))
    assert container.accent_color == 0xE67E22
    text_body = next(i.content for i in container.children if isinstance(i, discord.ui.TextDisplay))
    assert "01/12/2026" in text_body
    assert "Presentes:** `1/2`" in text_body
    assert "✅ <@101>" in text_body
    assert "❌ <@102>" in text_body
