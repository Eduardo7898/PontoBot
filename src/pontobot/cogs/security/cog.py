"""Cog do Sistema de Segurança (Anti-Raid e Anti-Spam), adaptado do ModBot."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import defaultdict, deque
from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import get_guild_module_config, is_module_enabled

from .helpers import (
    SPAM_MAX_MESSAGES,
    SPAM_REPEAT_COUNT,
    SPAM_REPEAT_WINDOW_SECONDS,
    SPAM_TIMEOUT_MINUTES,
    SPAM_WINDOW_SECONDS,
    apply_antispam_punishment,
    delete_spam_messages,
    send_security_notice,
    strip_member_roles,
)

if TYPE_CHECKING:
    from pontobot import PontoBot


class Security(commands.Cog):
    """Cog de proteção Anti-Raid (Anti-Bot) e Anti-Spam."""

    def __init__(self, bot: PontoBot) -> None:
        self.bot = bot
        self._antispam_cache: dict[int, tuple[bool, int | None]] = {}
        self._spam_history: dict[tuple[int, int], deque[tuple[float, str, discord.Message]]] = defaultdict(deque)
        self._spam_strikes: dict[tuple[int, int], int] = {}
        self._spam_locks: dict[tuple[int, int], asyncio.Lock] = defaultdict(asyncio.Lock)
        self._last_spam_cleanup: float = 0.0

    def _cleanup_spam_state(self, now_mono: float) -> None:
        self._last_spam_cleanup = now_mono
        stale = [
            k for k, h in self._spam_history.items() if not h or (now_mono - h[-1][0]) > SPAM_REPEAT_WINDOW_SECONDS
        ]
        for key in stale:
            if (lock := self._spam_locks.get(key)) and lock.locked():
                continue
            self._spam_history.pop(key, None)
            self._spam_strikes.pop(key, None)
            self._spam_locks.pop(key, None)

    def invalidate_guild_cache(self, guild_id: int) -> None:
        self._antispam_cache.pop(guild_id, None)

    async def _get_antispam_settings(self, guild_id: int) -> tuple[bool, int | None]:
        if guild_id in self._antispam_cache:
            return self._antispam_cache[guild_id]
        mod_cfg = await get_guild_module_config(guild_id)
        guild_data = await self.bot.db.get_guild(guild_id)
        enabled = bool(mod_cfg.mod_security_enabled and mod_cfg.anti_spam_enabled)
        master_id = guild_data.master_role_id if guild_data else None
        settings = (enabled, master_id)
        self._antispam_cache[guild_id] = settings
        return settings

    async def _get_log_channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        mod_cfg = await get_guild_module_config(guild.id)
        if not mod_cfg.antiraid_channel_id:
            return None
        channel = guild.get_channel(mod_cfg.antiraid_channel_id)
        return channel if isinstance(channel, discord.TextChannel) else None

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        if not member.bot:
            return
        guild = member.guild
        if not await is_module_enabled(guild.id, "security"):
            return
        mod_cfg = await get_guild_module_config(guild.id)
        if not mod_cfg.raid_protection_enabled:
            return

        guild_data = await self.bot.db.get_guild(guild.id)
        master_role_id = guild_data.master_role_id if guild_data else None
        added_by = None
        now = discord.utils.utcnow()

        try:
            async for entry in guild.audit_logs(limit=6, action=discord.AuditLogAction.bot_add):
                if entry.target and entry.target.id == member.id and (now - entry.created_at).total_seconds() <= 60:
                    added_by = entry.user
                    break
        except (discord.Forbidden, discord.HTTPException):
            pass

        if added_by:
            if added_by.id == guild.owner_id:
                return
            if (
                isinstance(added_by, discord.Member)
                and master_role_id
                and any(r.id == master_role_id for r in added_by.roles)
            ):
                return

        if guild.me and guild.me.guild_permissions.kick_members:
            with contextlib.suppress(discord.HTTPException):
                await member.kick(reason="Anti-Raid: Bot adicionado sem autorização da administração.")

        roles_stripped = False
        if (
            added_by
            and not added_by.bot
            and isinstance(added_by, discord.Member)
            and mod_cfg.antiraid_punish_mode == "strip_roles"
            and guild.me
            and guild.me.guild_permissions.manage_roles
        ):
            roles_stripped = await strip_member_roles(
                added_by, guild, "Anti-Raid: Adicionou bot sem autorização."
            )

        log_channel = await self._get_log_channel(guild)
        if log_channel:
            adder_text = added_by.mention if added_by else "Não identificado (verifique Audit Logs)"
            punish_text = (
                "O usuário perdeu seus cargos."
                if roles_stripped
                else "Nenhum cargo foi retirado (Modo apenas expulsar)."
            )
            desc = (
                "🛡️ **Ação Anti-Raid Executada**\n\n"
                f"• **Bot Expulso:** `{member.name}` (`{member.id}`)\n"
                f"• **Adicionado por:** {adder_text}\n"
                f"• **Punição:** {punish_text}"
            )
            await send_security_notice(
                log_channel, "", desc, guild.name, get_system_color(), unix_ts=int(now.timestamp())
            )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if not message.guild or not self.bot.user or message.author.id == self.bot.user.id:
            return
        antispam_enabled, master_role_id = await self._get_antispam_settings(message.guild.id)
        if not antispam_enabled:
            return

        key = (message.guild.id, message.author.id)
        now_mono = time.monotonic()
        if now_mono - self._last_spam_cleanup >= 600:
            self._cleanup_spam_state(now_mono)
        async with self._spam_locks[key]:
            history = self._spam_history[key]
            normalized = message.content.strip().lower()
            history.append((now_mono, normalized, message))

            while history and (now_mono - history[0][0]) > SPAM_REPEAT_WINDOW_SECONDS:
                history.popleft()

            recent_burst = [item for item in history if (now_mono - item[0]) <= SPAM_WINDOW_SECONDS]
            repeated_msgs = [item for item in history if normalized and item[1] == normalized]
            is_spam = len(recent_burst) >= SPAM_MAX_MESSAGES or len(repeated_msgs) >= SPAM_REPEAT_COUNT
            if not is_spam:
                return

            msgs_to_delete = [
                item[2] for item in (recent_burst if len(recent_burst) >= SPAM_MAX_MESSAGES else repeated_msgs)
            ]
            history.clear()
            await delete_spam_messages(message.channel, msgs_to_delete)

            strikes = self._spam_strikes.get(key, 0) + 1
            self._spam_strikes[key] = strikes

            now_unix = int(time.time())
            color = get_system_color()
            log_channel: discord.TextChannel | None = None
            with contextlib.suppress(Exception):
                log_channel = await self._get_log_channel(message.guild)

            if strikes == 1:
                title = "🚫 Aviso de Anti-Spam (1/2)"
                desc = (
                    f"{message.author.mention}, você está enviando mensagens repetidas ou em excesso muito rápido.\n"
                    f"Reduza o ritmo agora ou na próxima ocorrência (**2/2**) você receberá um "
                    f"**timeout de {SPAM_TIMEOUT_MINUTES} minutos**."
                )
                await send_security_notice(
                    message.channel,
                    title,
                    desc,
                    message.guild.name,
                    color,
                    unix_ts=now_unix,
                    delete_after=10,
                )
                await send_security_notice(
                    log_channel,
                    title,
                    (
                        f"• **Usuário:** {message.author.mention} (`{message.author.id}`)\n"
                        f"• **Canal:** {message.channel.mention}\n"
                        "• **Ação:** Aviso automático (1/2) e limpeza de mensagens."
                    ),
                    message.guild.name,
                    color,
                    unix_ts=now_unix,
                )
                return

            self._spam_strikes.pop(key, None)
            if isinstance(message.author, discord.Member):
                punish_detail = await apply_antispam_punishment(message.author, message.guild, master_role_id)
                title = "⛔ Punição de Anti-Spam (2/2)"
                desc = (
                    f"{message.author.mention} continuou enviando mensagens repetidas ou em excesso "
                    f"após o aviso e {punish_detail}"
                )
                await send_security_notice(
                    message.channel,
                    title,
                    desc,
                    message.guild.name,
                    color,
                    unix_ts=now_unix,
                    delete_after=15,
                )
                await send_security_notice(
                    log_channel,
                    title,
                    (
                        f"• **Usuário:** {message.author.mention} (`{message.author.id}`)\n"
                        f"• **Canal:** {message.channel.mention}\n"
                        f"• **Ação:** {punish_detail}"
                    ),
                    message.guild.name,
                    color,
                    unix_ts=now_unix,
                )
