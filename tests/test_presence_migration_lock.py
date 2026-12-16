"""Tests for live daily presence list updates and migration idempotency lock."""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from pontobot.cogs.attendance import cog as attendance_cog_mod
from pontobot.cogs.attendance import migration as migration_mod
from pontobot.cogs.attendance import runtime as runtime_mod
from pontobot.cogs.management import presence_view as mgmt_presence


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    rt_file = tmp_path / "presence_runtime.json"
    monkeypatch.setattr(runtime_mod, "PRESENCE_RUNTIME_FILE", rt_file)
    monkeypatch.setattr(runtime_mod, "_RUNTIME_CACHE", None)
    monkeypatch.setattr(runtime_mod, "_RUNTIME_CACHE_PATH", None)
    yield


@pytest.mark.asyncio
async def test_upsert_daily_presence_log_updates_existing_message():
    sent_msg = MagicMock(spec=discord.Message, id=777, edit=AsyncMock())
    log_ch = MagicMock(
        spec=discord.TextChannel,
        send=AsyncMock(return_value=sent_msg),
        fetch_message=AsyncMock(return_value=sent_msg),
    )

    guild = MagicMock(spec=discord.Guild, id=55, name="Guild 55")
    guild.get_channel = MagicMock(return_value=log_ch)
    guild.get_member = MagicMock(return_value=None)

    runtime_mod.save_presence_runtime(guild.id, log_channel_id=321, panel_color=0x2ECC71)
    target_day = date(2026, 12, 16)

    m1 = SimpleNamespace(user=SimpleNamespace(user_id=101), registered_at=target_day)
    m2 = SimpleNamespace(user=SimpleNamespace(user_id=102), registered_at=target_day)

    bot = MagicMock()
    bot.db = MagicMock()
    bot.db.get_guild_members = AsyncMock(return_value=[m1, m2])
    bot.db.get_day_attendance = AsyncMock(return_value={101: datetime(2026, 12, 16, 8, 30, tzinfo=UTC)})

    guild_data = SimpleNamespace(timezone="UTC", special_role_id=None)

    await migration_mod.upsert_daily_presence_log(bot, guild, guild_data, target_day)
    log_ch.send.assert_awaited_once()
    first_view = log_ch.send.call_args.kwargs["view"]
    first_text = next(
        i.content for i in first_view.children[0].children if isinstance(i, discord.ui.TextDisplay)
    )
    assert "Presentes:** `1/2`" in first_text
    assert "✅ <@101>" in first_text
    assert "❌ <@102>" in first_text

    # Second user clocks in -> edits existing message instead of sending a new one
    bot.db.get_day_attendance = AsyncMock(
        return_value={
            101: datetime(2026, 12, 16, 8, 30, tzinfo=UTC),
            102: datetime(2026, 12, 16, 9, 0, tzinfo=UTC),
        }
    )
    await migration_mod.upsert_daily_presence_log(bot, guild, guild_data, target_day)
    log_ch.send.assert_awaited_once()
    sent_msg.edit.assert_awaited_once()
    updated_view = sent_msg.edit.call_args.kwargs["view"]
    updated_text = next(
        i.content for i in updated_view.children[0].children if isinstance(i, discord.ui.TextDisplay)
    )
    assert "Presentes:** `2/2`" in updated_text
    assert "✅ <@102>" in updated_text
    assert "❌ <@102>" not in updated_text


@pytest.mark.asyncio
async def test_migrate_history_lock_prevents_duplicates_and_warns(monkeypatch):
    guild = MagicMock(spec=discord.Guild, id=66, name="Guild 66")
    runtime_mod.set_history_migrated(guild.id, True)

    inter = MagicMock(spec=discord.Interaction)
    inter.guild = guild
    inter.response = MagicMock(defer=AsyncMock())
    inter.edit_original_response = AsyncMock()
    inter.followup = MagicMock(send=AsyncMock())

    monkeypatch.setattr(
        mgmt_presence.Guild, "get_or_none", AsyncMock(return_value=SimpleNamespace(clock_channel_id=100))
    )
    monkeypatch.setattr(
        mgmt_presence, "migrate_guild_attendance_history", AsyncMock(return_value=(5, 10, 0))
    )
    monkeypatch.setattr(mgmt_presence, "send_migrated_daily_presence_logs", AsyncMock(return_value=0))
    monkeypatch.setattr(mgmt_presence.PresenceConfigView, "build_embed", AsyncMock(return_value=MagicMock()))

    view = mgmt_presence.PresenceConfigView(MagicMock(), owner_id=1, lang="pt-br")
    await view.migrate_history.callback(inter)

    msg = inter.followup.send.call_args.args[0]
    assert "já foram migrados anteriormente" in msg


@pytest.mark.asyncio
async def test_on_member_remove_cleans_only_target_guild(monkeypatch):
    guild = MagicMock(spec=discord.Guild, id=101, name="Guild 101")
    member = MagicMock(spec=discord.Member, id=999, guild=guild)

    bot = MagicMock()
    bot.embed_colors = {"success": 0x2ECC71}
    bot.db = MagicMock()
    bot.db.remove_member = AsyncMock()
    bot.db.get_guild = AsyncMock(return_value=SimpleNamespace(timezone="UTC", special_role_id=None))
    bot.add_view = MagicMock()

    monkeypatch.setattr(attendance_cog_mod, "is_module_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(attendance_cog_mod, "get_daily_log_message_id", MagicMock(return_value=None))
    upsert_mock = AsyncMock()
    monkeypatch.setattr(attendance_cog_mod, "upsert_daily_presence_log", upsert_mock)

    cog = attendance_cog_mod.Attendance(bot)
    await cog.on_member_remove(member)

    bot.db.remove_member.assert_awaited_once_with(101, 999)
    upsert_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_migrate_history_converts_utc_message_to_guild_timezone(monkeypatch):
    # 01:30 UTC on Dec 16 == 22:30 BRT on Dec 15 in America/Sao_Paulo
    utc_dt = datetime(2026, 12, 16, 1, 30, tzinfo=UTC)
    msg = MagicMock(
        author=MagicMock(id=70, bot=False, name="u70", display_name="U70"),
        content="!ponto",
        created_at=utc_dt,
    )

    async def fake_history(**kwargs):
        assert kwargs.get("limit") is None
        yield msg

    channel = MagicMock(spec=discord.TextChannel, history=fake_history)
    guild = MagicMock(spec=discord.Guild, id=77, members=[SimpleNamespace(id=70)], get_channel=MagicMock(return_value=channel))

    bot = MagicMock()
    bot.db = MagicMock()
    bot.db.ensure_member = AsyncMock(return_value=MagicMock())
    bot.db.register_attendance = AsyncMock(return_value=True)
    bot.db.set_last_verification = AsyncMock()

    monkeypatch.setattr(migration_mod.Attendance, "filter", MagicMock(return_value=MagicMock(count=AsyncMock(return_value=0))))
    monkeypatch.setattr(migration_mod.Member, "filter", MagicMock(return_value=MagicMock(count=AsyncMock(return_value=1))))

    guild_data = SimpleNamespace(clock_channel_id=100, timezone="America/Sao_Paulo")
    await migration_mod.migrate_guild_attendance_history(bot, guild, guild_data)

    registered_dt = bot.db.register_attendance.call_args.args[1]
    assert registered_dt.date() == date(2026, 12, 15)
    assert registered_dt.strftime("%H:%M") == "22:30"


def test_safe_zoneinfo_falls_back_on_invalid():
    tz = runtime_mod.safe_zoneinfo("Invalid/Timezone")
    assert str(tz) == "America/Sao_Paulo"
