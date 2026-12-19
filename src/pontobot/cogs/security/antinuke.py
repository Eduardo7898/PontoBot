"""Cog do Sistema Anti-Nuke com Auto-Recovery e alertas visuais V2."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import defaultdict, deque
from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import get_guild_module_config

from .antinuke_helpers import (
    ANTINUKE_AUDIT_MAX_AGE,
    ANTINUKE_PUNISH_COOLDOWN,
    AntiNukeSettings,
    apply_antinuke_punishment,
    build_antinuke_log_description,
    build_antinuke_settings,
    resolve_audit_executor,
)
from .antinuke_recovery import ChannelSnapshot, RecoveryReport, RoleSnapshot, SnapshotStore, recover_deleted_items
from .antinuke_views import AntiNukeAlertView

if TYPE_CHECKING:
    from pontobot import PontoBot


class AntiNuke(commands.Cog):
    """Cog de proteção Anti-Nuke com snapshot, Auto-Recovery e logs V2."""

    def __init__(self, bot: PontoBot) -> None:
        self.bot = bot
        self.snapshots = SnapshotStore()
        self._settings_cache: dict[int, AntiNukeSettings] = {}
        self._action_history: dict[tuple[int, int, str], deque[float]] = defaultdict(deque)
        self._deleted_channels: dict[tuple[int, int], list[ChannelSnapshot]] = defaultdict(list)
        self._deleted_roles: dict[tuple[int, int], list[RoleSnapshot]] = defaultdict(list)
        self._punish_cooldowns: dict[tuple[int, int], float] = {}
        self._locks: dict[tuple[int, int], asyncio.Lock] = defaultdict(asyncio.Lock)
        self._seen_audit_ids: deque[int] = deque(maxlen=500)
        self._last_cleanup: float = 0.0

    def invalidate_guild_cache(self, guild_id: int) -> None:
        """Invalida o cache de configurações Anti-Nuke de um servidor."""
        self._settings_cache.pop(guild_id, None)

    def _cleanup_state(self, now_mono: float) -> None:
        self._last_cleanup = now_mono
        for key in [k for k, h in self._action_history.items() if not h or (now_mono - h[-1]) > 60]:
            if (lock := self._locks.get((key[0], key[1]))) and lock.locked():
                continue
            self._action_history.pop(key, None)
        for key in [k for k, ts in self._punish_cooldowns.items() if (now_mono - ts) > ANTINUKE_PUNISH_COOLDOWN]:
            self._punish_cooldowns.pop(key, None)
            self._deleted_channels.pop(key, None)
            self._deleted_roles.pop(key, None)

    async def _get_settings(self, guild_id: int) -> AntiNukeSettings:
        if guild_id in self._settings_cache:
            return self._settings_cache[guild_id]
        cfg = await get_guild_module_config(guild_id)
        settings = build_antinuke_settings(cfg)
        self._settings_cache[guild_id] = settings
        return settings

    def _is_exempt(self, executor: discord.abc.User, guild: discord.Guild, settings: AntiNukeSettings) -> bool:
        if (self.bot.user and executor.id == self.bot.user.id) or executor.id == guild.owner_id:
            return True
        if executor.id in settings.whitelist_users:
            return True
        if isinstance(executor, discord.Member) and settings.whitelist_roles:
            return any(r.id in settings.whitelist_roles for r in executor.roles)
        return False

    async def _record_and_evaluate(
        self,
        guild: discord.Guild,
        action_key: str,
        audit_action: discord.AuditLogAction,
        target_desc: str,
        *,
        target_id: int | None = None,
        deleted_channel: ChannelSnapshot | None = None,
        deleted_role: RoleSnapshot | None = None,
    ) -> None:
        settings = await self._get_settings(guild.id)
        if not settings.enabled:
            return

        executor, _ = await resolve_audit_executor(
            guild,
            audit_action,
            target_id=target_id,
            seen_entry_ids=self._seen_audit_ids,
            max_age_seconds=ANTINUKE_AUDIT_MAX_AGE,
        )
        if executor is None or self._is_exempt(executor, guild, settings):
            return

        now_mono = time.monotonic()
        if now_mono - self._last_cleanup >= 600:
            self._cleanup_state(now_mono)

        actor_key = (guild.id, executor.id)
        hist_key = (guild.id, executor.id, action_key)
        threshold = settings.limits.get(action_key, 3)

        async with self._locks[actor_key]:
            if deleted_channel is not None:
                self._deleted_channels[actor_key].append(deleted_channel)
            if deleted_role is not None:
                self._deleted_roles[actor_key].append(deleted_role)

            last_punished = self._punish_cooldowns.get(actor_key)
            if last_punished is not None and (now_mono - last_punished) < ANTINUKE_PUNISH_COOLDOWN:
                return

            history = self._action_history[hist_key]
            history.append(now_mono)
            while history and (now_mono - history[0]) > settings.window_seconds:
                history.popleft()

            count = len(history)
            if count < threshold:
                return

            history.clear()
            self._punish_cooldowns[actor_key] = now_mono
            ch_to_restore = self._deleted_channels.pop(actor_key, [])
            roles_to_restore = self._deleted_roles.pop(actor_key, [])

        reason = f"Anti-Nuke: {action_key} ({count}x em {settings.window_seconds}s)."
        punish_detail, removed_role_ids, timeout_ok = await apply_antinuke_punishment(
            executor, guild, settings.punish_mode, settings.timeout_minutes, reason
        )

        report = RecoveryReport()
        if settings.auto_recovery and (ch_to_restore or roles_to_restore):
            report = await recover_deleted_items(guild, ch_to_restore, roles_to_restore)

        log_channel = guild.get_channel(settings.log_channel_id) if settings.log_channel_id else None
        if isinstance(log_channel, discord.TextChannel):
            desc = build_antinuke_log_description(
                executor, action_key, count, settings.window_seconds, target_desc, punish_detail, report.summary_line()
            )
            view = AntiNukeAlertView(
                self.bot,
                "🚨 Ação Anti-Nuke Executada",
                desc,
                guild.name,
                get_system_color(),
                unix_ts=int(time.time()),
                offender_id=executor.id,
                removed_role_ids=removed_role_ids,
                timeout_applied=timeout_ok,
                report=report,
            )
            with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                await log_channel.send(view=view, allowed_mentions=discord.AllowedMentions(users=True))

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        for guild in self.bot.guilds:
            self.snapshots.capture_guild(guild)

    @commands.Cog.listener()
    async def on_guild_available(self, guild: discord.Guild) -> None:
        self.snapshots.capture_guild(guild)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        snap = self.snapshots.get_channel(channel.guild.id, channel.id) or self.snapshots.snapshot_channel(channel)
        await self._record_and_evaluate(
            channel.guild, "channel_delete", discord.AuditLogAction.channel_delete,
            f"`#{channel.name}` (`{channel.id}`)", target_id=channel.id, deleted_channel=snap,
        )

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        self.snapshots.upsert_channel(channel)
        await self._record_and_evaluate(
            channel.guild, "channel_create", discord.AuditLogAction.channel_create,
            f"`#{channel.name}` (`{channel.id}`)", target_id=channel.id,
        )

    @commands.Cog.listener()
    async def on_guild_channel_update(
        self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel
    ) -> None:
        self.snapshots.upsert_channel(after)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        snap = self.snapshots.get_role(role.guild.id, role.id) or self.snapshots.snapshot_role(role)
        await self._record_and_evaluate(
            role.guild, "role_delete", discord.AuditLogAction.role_delete,
            f"`@{role.name}` (`{role.id}`)", target_id=role.id, deleted_role=snap,
        )

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        self.snapshots.upsert_role(role)
        await self._record_and_evaluate(
            role.guild, "role_create", discord.AuditLogAction.role_create,
            f"`@{role.name}` (`{role.id}`)", target_id=role.id,
        )

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role) -> None:
        self.snapshots.upsert_role(after)
        if not before.permissions.administrator and after.permissions.administrator:
            await self._record_and_evaluate(
                after.guild, "role_admin_grant", discord.AuditLogAction.role_update,
                f"`@{after.name}` (`{after.id}`)", target_id=after.id,
            )

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        await self._record_and_evaluate(
            guild, "member_ban", discord.AuditLogAction.ban, f"`{user.name}` (`{user.id}`)", target_id=user.id
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self._record_and_evaluate(
            member.guild, "member_kick", discord.AuditLogAction.kick,
            f"`{member.name}` (`{member.id}`)", target_id=member.id,
        )

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel) -> None:
        await self._record_and_evaluate(
            channel.guild, "webhook_create", discord.AuditLogAction.webhook_create, f"Canal {channel.mention}"
        )
