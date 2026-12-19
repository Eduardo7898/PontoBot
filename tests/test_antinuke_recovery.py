from unittest.mock import AsyncMock, MagicMock

import discord

from pontobot.cogs.management.security_modals import AntiNukeParamsModal, AntiNukeWhitelistModal
from pontobot.cogs.management.security_view import SecurityConfigView
from pontobot.cogs.security.antinuke_recovery import (
    ChannelSnapshot,
    RecoveryReport,
    RoleSnapshot,
    recover_deleted_items,
)
from pontobot.cogs.security.antinuke_views import AntiNukeAlertView
from pontobot.cogs.security.helpers import AntiSpamNoticeView


def _make_guild(guild_id: int = 1, owner_id: int = 555) -> MagicMock:
    guild = MagicMock(spec=discord.Guild)
    guild.id = guild_id
    guild.name = "Servidor Teste"
    guild.owner_id = owner_id
    guild.default_role = MagicMock(spec=discord.Role)
    guild.text_channels = []
    return guild


async def test_alert_quick_buttons_restored_lockdown_and_revert():
    bot = MagicMock()
    bot.has_access = AsyncMock(return_value=True)
    guild = _make_guild()

    attacker = MagicMock(spec=discord.Member)
    attacker.id = 321
    attacker.mention = "<@321>"
    attacker.is_timed_out = MagicMock(return_value=True)
    attacker.timeout = AsyncMock()
    attacker.add_roles = AsyncMock()
    guild.get_member = MagicMock(return_value=attacker)
    guild.get_role = MagicMock(return_value=MagicMock(spec=discord.Role))

    text_ch = MagicMock(spec=discord.TextChannel)
    text_ch.overwrites_for = MagicMock(return_value=discord.PermissionOverwrite(send_messages=True))
    text_ch.set_permissions = AsyncMock()
    guild.text_channels = [text_ch]

    report = RecoveryReport(restored_channels=["#geral (texto)"], restored_roles=["@Mod"])
    view = AntiNukeAlertView(
        bot,
        "🚨 Ação Anti-Nuke Executada",
        "desc",
        guild.name,
        0x5865F2,
        unix_ts=1797245848,
        offender_id=321,
        removed_role_ids=[11],
        timeout_applied=True,
        report=report,
    )

    staff = MagicMock(spec=discord.Member)
    inter = MagicMock(spec=discord.Interaction)
    inter.guild = guild
    inter.user = staff
    inter.response = MagicMock()
    inter.response.send_message = AsyncMock()
    inter.response.defer = AsyncMock()
    inter.followup = MagicMock()
    inter.followup.send = AsyncMock()

    await view._on_view_restored(inter)
    assert isinstance(inter.response.send_message.call_args.kwargs["view"], AntiSpamNoticeView)

    await view._on_lockdown(inter)
    text_ch.set_permissions.assert_awaited_once()
    inter.followup.send.assert_awaited_once()

    await view._on_revert(inter)
    attacker.timeout.assert_awaited_with(None, reason=f"Reversão de punição Anti-Nuke por {staff}.")
    attacker.add_roles.assert_awaited_once()


async def test_recover_deleted_items_records_failures():
    guild = _make_guild()
    guild.create_role = AsyncMock(side_effect=discord.Forbidden(MagicMock(), "no perm"))
    guild.create_text_channel = AsyncMock(side_effect=discord.Forbidden(MagicMock(), "no perm"))

    report = await recover_deleted_items(
        guild,
        [ChannelSnapshot(1, "vip", discord.ChannelType.text, None, None, None, 0, False, 0, None, None)],
        [RoleSnapshot(2, "Mod", 0, 0, 1, False, False)],
    )
    assert len(report.failures) == 2
    assert "sem permissão" in report.failures[0]


async def test_security_config_view_and_modals():
    guild = _make_guild(guild_id=88)
    cog = MagicMock()
    cog.bot = MagicMock()
    cog.bot.get_cog = MagicMock(return_value=None)
    view = SecurityConfigView(cog, owner_id=555, lang="pt-BR")

    inter = MagicMock(spec=discord.Interaction)
    inter.guild = guild
    inter.response = MagicMock()
    inter.response.edit_message = AsyncMock()
    inter.response.send_message = AsyncMock()

    params_modal = AntiNukeParamsModal(view, 10, 30, "{}")
    params_modal.window_input._value = "12"
    params_modal.timeout_input._value = "45"
    params_modal.limits_input._value = "channel_delete=4\nmember_ban=2"
    await params_modal.on_submit(inter)

    wl_modal = AntiNukeWhitelistModal(view, "[]", "[]")
    wl_modal.users_input._value = "111, <@222>"
    wl_modal.roles_input._value = "333"
    await wl_modal.on_submit(inter)

    embed = await SecurityConfigView.build_embed(guild)
    nuke_field = embed.fields[1].value
    assert "`12s`" in nuke_field
    assert "`45 min`" in nuke_field
    assert "`2` usuário(s), `1` cargo(s)" in nuke_field
