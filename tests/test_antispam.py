from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import discord

from pontobot.cogs.security.cog import Security
from pontobot.cogs.security.helpers import (
    SPAM_MAX_MESSAGES,
    SPAM_REPEAT_COUNT,
    SPAM_TIMEOUT_MINUTES,
    AntiSpamNoticeView,
    apply_antispam_punishment,
    delete_spam_messages,
)


def _make_bot(user_id: int = 999) -> MagicMock:
    bot = MagicMock()
    bot.user = MagicMock()
    bot.user.id = user_id
    bot.db = MagicMock()
    bot.db.get_guild = AsyncMock(return_value=MagicMock(master_role_id=777, timezone="America/Sao_Paulo"))
    return bot


def _make_message(
    msg_id: int,
    content: str = "oi",
    author_id: int = 123,
    guild_id: int = 1,
    is_member: bool = True,
) -> MagicMock:
    msg = MagicMock()
    msg.id = msg_id
    msg.content = content
    msg.delete = AsyncMock()
    msg.guild = MagicMock(spec=discord.Guild)
    msg.guild.id = guild_id
    msg.guild.name = "Servidor Teste"
    msg.guild.owner_id = 555
    msg.guild.me = MagicMock()
    msg.guild.me.top_role = MagicMock()
    msg.channel = MagicMock(spec=discord.TextChannel)
    msg.channel.send = AsyncMock()
    msg.channel.delete_messages = AsyncMock()

    author = MagicMock(spec=discord.Member) if is_member else MagicMock()
    author.id = author_id
    author.bot = False
    author.mention = f"<@{author_id}>"
    author.guild_permissions = MagicMock(administrator=False)
    author.roles = []
    author.timeout = AsyncMock()
    author.kick = AsyncMock()
    author.edit = AsyncMock()
    msg.author = author
    return msg


async def test_antispam_settings_cache_and_invalidation():
    cog = Security(_make_bot())
    cfg = MagicMock(mod_security_enabled=True, anti_spam_enabled=True)

    with patch("pontobot.cogs.security.cog.get_guild_module_config", AsyncMock(return_value=cfg)) as mock_cfg:
        assert await cog._get_antispam_settings(1) == (True, 777)
        assert await cog._get_antispam_settings(1) == (True, 777)
        assert mock_cfg.await_count == 1

        cog.invalidate_guild_cache(1)
        assert await cog._get_antispam_settings(1) == (True, 777)
        assert mock_cfg.await_count == 2


async def test_on_message_ignores_dm_self_and_disabled():
    cog = Security(_make_bot(user_id=999))
    cog._get_antispam_settings = AsyncMock(return_value=(False, None))

    dm_msg = _make_message(1)
    dm_msg.guild = None
    await cog.on_message(dm_msg)

    self_msg = _make_message(2, author_id=999)
    await cog.on_message(self_msg)

    disabled_msg = _make_message(3, author_id=100)
    await cog.on_message(disabled_msg)

    assert len(cog._spam_history) == 0


async def test_burst_spam_triggers_warning_and_punishment():
    cog = Security(_make_bot())
    cog._get_antispam_settings = AsyncMock(return_value=(True, None))

    with patch("pontobot.cogs.security.cog.time.monotonic", return_value=100.0):
        # 1st strike: 5 distinct messages in burst window
        for i in range(SPAM_MAX_MESSAGES - 1):
            msg = _make_message(i + 1, content=f"msg {i}")
            await cog.on_message(msg)
        assert cog._spam_strikes == {}

        last_msg = _make_message(SPAM_MAX_MESSAGES, content="msg final")
        await cog.on_message(last_msg)

        assert cog._spam_strikes[(1, 123)] == 1
        last_msg.channel.delete_messages.assert_awaited_once()
        from pontobot.utils.bot_personalization import get_system_color

        sent_view = last_msg.channel.send.call_args.kwargs["view"]
        container = sent_view.children[0]
        assert isinstance(container, discord.ui.Container)
        assert container.accent_color == get_system_color()
        texts = [item.content for item in container.children if isinstance(item, discord.ui.TextDisplay)]
        assert "Aviso de Anti-Spam (1/2)" in texts[0]
        assert "Sistema de Segurança • Servidor Teste • <t:" in texts[1]
        assert ":F>" in texts[1]

        # 2nd strike: triggers timeout punishment and clears strikes
        for i in range(SPAM_MAX_MESSAGES):
            msg = _make_message(100 + i, content=f"burst2 {i}")
            await cog.on_message(msg)

        assert (1, 123) not in cog._spam_strikes
        msg.author.timeout.assert_awaited_once()
        sent_view_2 = msg.channel.send.call_args.kwargs["view"]
        texts_2 = [
            item.content for item in sent_view_2.children[0].children if isinstance(item, discord.ui.TextDisplay)
        ]
        assert "Punição de Anti-Spam (2/2)" in texts_2[0]


async def test_repeated_spam_and_window_expiration():
    cog = Security(_make_bot())
    cog._get_antispam_settings = AsyncMock(return_value=(True, None))
    cog._get_log_channel = AsyncMock(return_value=None)

    # Old message at t=0.0 expires when t=20.0 (> SPAM_REPEAT_WINDOW_SECONDS)
    with patch("pontobot.cogs.security.cog.time.monotonic", side_effect=[0.0, 20.0, 21.0]):
        for i in range(SPAM_REPEAT_COUNT):
            await cog.on_message(_make_message(i + 1, content="  Olá  "))
    assert cog._spam_strikes == {}

    # 3 identical normalized messages within window trigger strike 1
    with patch("pontobot.cogs.security.cog.time.monotonic", side_effect=[30.0, 31.0, 32.0]):
        for i in range(SPAM_REPEAT_COUNT):
            msg = _make_message(10 + i, content="  SPAM  " if i % 2 else "spam")
            await cog.on_message(msg)

    assert cog._spam_strikes[(1, 123)] == 1
    msg.channel.delete_messages.assert_awaited_once()


async def test_delete_spam_messages_dedup_and_fallback():
    channel = MagicMock(spec=discord.TextChannel)
    channel.delete_messages = AsyncMock(side_effect=discord.HTTPException(MagicMock(), "err"))
    m1 = _make_message(1)
    m2 = _make_message(2)

    await delete_spam_messages(channel, [m1, m1, m2])

    assert len(channel.delete_messages.call_args.args[0]) == 2
    m1.delete.assert_awaited_once()
    m2.delete.assert_awaited_once()


async def test_apply_antispam_punishment_variants():
    guild = MagicMock(spec=discord.Guild)
    guild.owner_id = 555
    guild.me = MagicMock()
    top_role = MagicMock()
    guild.me.top_role = top_role

    # Bot member -> kick
    bot_member = _make_message(1).author
    bot_member.bot = True
    res_bot = await apply_antispam_punishment(bot_member, guild, None)
    bot_member.kick.assert_awaited_once()
    assert "expulso" in res_bot

    # Guild owner -> no timeout
    owner = _make_message(2, author_id=555).author
    res_owner = await apply_antispam_punishment(owner, guild, None)
    owner.timeout.assert_not_awaited()
    assert "não foi possível" in res_owner

    # Master role member -> strips removable roles and applies timeout
    default_role = MagicMock()
    default_role.is_default.return_value = True
    default_role.managed = False
    default_role.__ge__ = lambda self, other: False

    master_role = MagicMock()
    master_role.id = 777
    master_role.is_default.return_value = False
    master_role.managed = False
    master_role.__ge__ = lambda self, other: False

    master_member = _make_message(3, author_id=321).author
    master_member.roles = [default_role, master_role]
    res_master = await apply_antispam_punishment(master_member, guild, 777)

    master_member.edit.assert_awaited_once()
    assert master_member.edit.call_args.kwargs["roles"] == [default_role]
    master_member.timeout.assert_awaited_once_with(
        timedelta(minutes=SPAM_TIMEOUT_MINUTES),
        reason="Anti-Spam: Reincidência (2/2) de spam/flood.",
    )
    assert "cargos removidos" in res_master


async def test_container_v2_footer_and_antispam_log_channel():
    view = AntiSpamNoticeView(
        "",
        "🛡️ **Ação Anti-Raid Executada**\n• Teste",
        "Servidor Universal",
        accent_color=0x5865F2,
        unix_ts=1797245848,
    )
    container = view.children[0]
    assert isinstance(container, discord.ui.Container)
    texts = [item.content for item in container.children if isinstance(item, discord.ui.TextDisplay)]
    assert not texts[0].startswith("### ")
    assert "Alerta Anti-Raid" not in texts[0]
    assert texts[-1] == "-# Sistema de Segurança • Servidor Universal • <t:1797245848:F>"

    cog = Security(_make_bot())
    cog._get_antispam_settings = AsyncMock(return_value=(True, None))
    log_channel = MagicMock(spec=discord.TextChannel)
    log_channel.send = AsyncMock()
    cog._get_log_channel = AsyncMock(return_value=log_channel)

    with patch("pontobot.cogs.security.cog.time.monotonic", return_value=200.0):
        for i in range(SPAM_MAX_MESSAGES):
            msg = _make_message(i + 10, content=f"spam {i}")
            msg.channel.mention = "#geral"
            await cog.on_message(msg)

    log_channel.send.assert_awaited_once()
    sent_view = log_channel.send.call_args.kwargs["view"]
    assert isinstance(sent_view, AntiSpamNoticeView)
