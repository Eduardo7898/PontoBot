from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from pontobot.cogs.security.antinuke import AntiNuke
from pontobot.cogs.security.antinuke_helpers import (
    ANTINUKE_THRESHOLDS,
    apply_antinuke_punishment,
    resolve_audit_executor,
)
from pontobot.cogs.security.antinuke_views import AntiNukeAlertView
from pontobot.utils.bot_personalization import get_system_color


def _make_bot(user_id: int = 999) -> MagicMock:
    bot = MagicMock()
    bot.user = MagicMock()
    bot.user.id = user_id
    bot.get_cog = MagicMock(return_value=None)
    bot.has_access = AsyncMock(return_value=True)
    return bot


def _make_guild(guild_id: int = 1, owner_id: int = 555) -> MagicMock:
    guild = MagicMock(spec=discord.Guild)
    guild.id = guild_id
    guild.name = "Servidor Teste"
    guild.owner_id = owner_id
    guild.default_role = MagicMock(spec=discord.Role)
    guild.me = MagicMock()
    guild.me.guild_permissions = MagicMock(ban_members=True, kick_members=True, manage_roles=True)
    guild.me.top_role = MagicMock()
    guild.channels = []
    guild.roles = []
    guild.text_channels = []
    guild.create_role = AsyncMock()
    guild.create_category = AsyncMock()
    guild.create_text_channel = AsyncMock()
    guild.create_voice_channel = AsyncMock()
    return guild


def _make_member(member_id: int = 123, *, is_admin: bool = False, role_ids: list[int] | None = None) -> MagicMock:
    member = MagicMock(spec=discord.Member)
    member.id = member_id
    member.bot = False
    member.name = f"user{member_id}"
    member.mention = f"<@{member_id}>"
    member.guild_permissions = MagicMock(administrator=is_admin)
    member.timeout = AsyncMock()
    member.edit = AsyncMock()
    member.add_roles = AsyncMock()
    member.is_timed_out = MagicMock(return_value=True)

    default_role = MagicMock()
    default_role.id = 0
    default_role.is_default.return_value = True
    default_role.managed = False
    default_role.__ge__ = lambda self, other: False

    roles = [default_role]
    for rid in role_ids or [10]:
        r = MagicMock()
        r.id = rid
        r.name = f"role-{rid}"
        r.is_default.return_value = False
        r.managed = False
        r.__ge__ = lambda self, other: False
        roles.append(r)
    member.roles = roles
    return member


def _make_audit_entry(entry_id: int, user: MagicMock, target_id: int | None = None, age_s: float = 1.0) -> MagicMock:
    entry = MagicMock(spec=discord.AuditLogEntry)
    entry.id = entry_id
    entry.user = user
    entry.created_at = discord.utils.utcnow() - timedelta(seconds=age_s)
    if target_id is not None:
        entry.target = MagicMock()
        entry.target.id = target_id
    else:
        entry.target = None
    return entry


async def test_audit_log_rejects_entries_older_than_5_seconds():
    guild = _make_guild()
    actor = _make_member(321)
    old_entry = _make_audit_entry(1, actor, target_id=10, age_s=6.0)

    async def _aiter(*args, **kwargs):
        yield old_entry

    guild.audit_logs = MagicMock(return_value=_aiter())
    user, entry = await resolve_audit_executor(guild, discord.AuditLogAction.channel_delete, target_id=10)
    assert user is None and entry is None


async def test_whitelist_owner_bot_and_no_admin_exemption():
    cog = AntiNuke(_make_bot(user_id=999))
    guild = _make_guild(owner_id=555)
    cfg = MagicMock(
        mod_security_enabled=True,
        antinuke_enabled=True,
        antinuke_punish_mode="strip_roles",
        antinuke_timeout_minutes=15,
        antinuke_window_seconds=10,
        antinuke_auto_recovery=True,
        antinuke_log_channel_id=None,
        antiraid_channel_id=888,
        antinuke_whitelist_users="[700]",
        antinuke_whitelist_roles="[701]",
        antinuke_action_limits="{}",
    )
    with patch("pontobot.cogs.security.antinuke.get_guild_module_config", AsyncMock(return_value=cfg)):
        settings = await cog._get_settings(1)

    assert cog._is_exempt(_make_member(999), guild, settings)
    assert cog._is_exempt(_make_member(555), guild, settings)
    assert cog._is_exempt(_make_member(700), guild, settings)
    assert cog._is_exempt(_make_member(702, role_ids=[701]), guild, settings)
    assert not cog._is_exempt(_make_member(321, is_admin=True), guild, settings)


async def test_admin_timeout_strips_roles_first_and_applies_timeout():
    guild = _make_guild()
    admin_member = _make_member(321, is_admin=True, role_ids=[11, 12])
    detail, removed_ids, timeout_ok = await apply_antinuke_punishment(
        admin_member, guild, "timeout", 20, "Anti-Nuke test"
    )
    admin_member.edit.assert_awaited_once()
    admin_member.timeout.assert_awaited_once()
    assert removed_ids == [11, 12]
    assert timeout_ok is True
    assert "20 min" in detail


async def test_mass_channel_delete_with_auto_recovery_and_v2_alert():
    cog = AntiNuke(_make_bot())
    guild = _make_guild()
    attacker = _make_member(321, is_admin=True, role_ids=[11])
    guild.get_member = MagicMock(return_value=attacker)

    recreated_ch = MagicMock(spec=discord.TextChannel)
    recreated_ch.name = "geral"
    guild.create_text_channel = AsyncMock(return_value=recreated_ch)

    log_channel = MagicMock(spec=discord.TextChannel)
    log_channel.send = AsyncMock()
    guild.get_channel = MagicMock(side_effect=lambda cid: log_channel if cid == 777 else None)

    cfg = MagicMock(
        mod_security_enabled=True,
        antinuke_enabled=True,
        antinuke_punish_mode="timeout",
        antinuke_timeout_minutes=30,
        antinuke_window_seconds=10,
        antinuke_auto_recovery=True,
        antinuke_log_channel_id=777,
        antiraid_channel_id=None,
        antinuke_whitelist_users="[]",
        antinuke_whitelist_roles="[]",
        antinuke_action_limits="{}",
    )
    with (
        patch("pontobot.cogs.security.antinuke.get_guild_module_config", AsyncMock(return_value=cfg)),
        patch("pontobot.cogs.security.antinuke.time.monotonic", return_value=100.0),
    ):
        for i in range(ANTINUKE_THRESHOLDS["channel_delete"]):
            ch = MagicMock(spec=discord.TextChannel)
            ch.id = 100 + i
            ch.name = f"canal-{i}"
            ch.type = discord.ChannelType.text
            ch.category_id = None
            ch.category = None
            ch.topic = "Tópico"
            ch.position = i
            ch.nsfw = False
            ch.slowmode_delay = 0
            ch.overwrites = {}
            ch.guild = guild
            with patch(
                "pontobot.cogs.security.antinuke.resolve_audit_executor",
                AsyncMock(return_value=(attacker, _make_audit_entry(200 + i, attacker, ch.id))),
            ):
                await cog.on_guild_channel_delete(ch)

    log_channel.send.assert_awaited_once()
    view = log_channel.send.call_args.kwargs["view"]
    assert isinstance(view, AntiNukeAlertView)
    container = view.children[0]
    assert isinstance(container, discord.ui.Container)
    assert container.accent_color == get_system_color()
    texts = [item.content for item in container.children if isinstance(item, discord.ui.TextDisplay)]
    assert "🚨 Ação Anti-Nuke Executada" in texts[0]
    assert "Itens Restaurados" in texts[0]
    assert texts[-1].startswith("-# Sistema de Segurança • Servidor Teste • <t:")
    assert texts[-1].endswith(":F>")
