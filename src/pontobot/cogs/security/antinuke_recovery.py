"""Snapshot e Auto-Recovery de canais e cargos para o Anti-Nuke."""

from __future__ import annotations

from dataclasses import dataclass, field

import discord

_CHANNEL_TYPE_LABELS: dict[discord.ChannelType, str] = {
    discord.ChannelType.text: "texto",
    discord.ChannelType.voice: "voz",
    discord.ChannelType.category: "categoria",
    discord.ChannelType.news: "anúncios",
    discord.ChannelType.stage_voice: "palco",
    discord.ChannelType.forum: "fórum",
}


@dataclass(slots=True)
class ChannelSnapshot:
    id: int
    name: str
    channel_type: discord.ChannelType
    category_id: int | None
    category_name: str | None
    topic: str | None
    position: int
    nsfw: bool
    slowmode_delay: int
    bitrate: int | None
    user_limit: int | None
    overwrites: list[tuple[int, bool, int, int]] = field(default_factory=list)


@dataclass(slots=True)
class RoleSnapshot:
    id: int
    name: str
    color_value: int
    permissions_value: int
    position: int
    hoist: bool
    mentionable: bool


@dataclass(slots=True)
class RecoveryReport:
    restored_channels: list[str] = field(default_factory=list)
    restored_roles: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    @property
    def has_entries(self) -> bool:
        return bool(self.restored_channels or self.restored_roles or self.failures)

    def summary_line(self) -> str | None:
        if not self.has_entries:
            return None
        parts: list[str] = []
        if self.restored_channels:
            parts.append(f"**{len(self.restored_channels)}** canal(is)")
        if self.restored_roles:
            parts.append(f"**{len(self.restored_roles)}** cargo(s)")
        if self.failures:
            parts.append(f"**{len(self.failures)}** falha(s)")
        return ", ".join(parts)

    def detail_text(self) -> str:
        sections: list[str] = []
        if self.restored_channels:
            items = "\n".join(f"• {c}" for c in self.restored_channels[:15])
            sections.append(f"**Canais restaurados:**\n{items}")
        if self.restored_roles:
            items = "\n".join(f"• {r}" for r in self.restored_roles[:15])
            sections.append(f"**Cargos restaurados:**\n{items}")
        if self.failures:
            items = "\n".join(f"• {f}" for f in self.failures[:15])
            sections.append(f"**Falhas:**\n{items}")
        return "\n\n".join(sections) if sections else "Nenhum item precisou ser restaurado."


class SnapshotStore:
    """Mantém snapshots em memória de canais e cargos por servidor."""

    def __init__(self) -> None:
        self.channels: dict[int, dict[int, ChannelSnapshot]] = {}
        self.roles: dict[int, dict[int, RoleSnapshot]] = {}

    def capture_guild(self, guild: discord.Guild) -> None:
        ch_map = self.channels.setdefault(guild.id, {})
        for ch in guild.channels:
            ch_map[ch.id] = self.snapshot_channel(ch)
        role_map = self.roles.setdefault(guild.id, {})
        for role in guild.roles:
            if not role.is_default() and not role.managed:
                role_map[role.id] = self.snapshot_role(role)

    @staticmethod
    def snapshot_channel(channel: discord.abc.GuildChannel) -> ChannelSnapshot:
        overwrites: list[tuple[int, bool, int, int]] = []
        for target, ov in channel.overwrites.items():
            allow, deny = ov.pair()
            overwrites.append((target.id, isinstance(target, discord.Role), allow.value, deny.value))
        return ChannelSnapshot(
            id=channel.id,
            name=channel.name,
            channel_type=channel.type,
            category_id=channel.category_id,
            category_name=channel.category.name if channel.category else None,
            topic=getattr(channel, "topic", None),
            position=channel.position,
            nsfw=bool(getattr(channel, "nsfw", False)),
            slowmode_delay=int(getattr(channel, "slowmode_delay", 0) or 0),
            bitrate=getattr(channel, "bitrate", None),
            user_limit=getattr(channel, "user_limit", None),
            overwrites=overwrites,
        )

    @staticmethod
    def snapshot_role(role: discord.Role) -> RoleSnapshot:
        return RoleSnapshot(
            id=role.id,
            name=role.name,
            color_value=role.color.value,
            permissions_value=role.permissions.value,
            position=role.position,
            hoist=role.hoist,
            mentionable=role.mentionable,
        )

    def upsert_channel(self, channel: discord.abc.GuildChannel) -> None:
        self.channels.setdefault(channel.guild.id, {})[channel.id] = self.snapshot_channel(channel)

    def upsert_role(self, role: discord.Role) -> None:
        if not role.is_default() and not role.managed:
            self.roles.setdefault(role.guild.id, {})[role.id] = self.snapshot_role(role)

    def get_channel(self, guild_id: int, channel_id: int) -> ChannelSnapshot | None:
        return self.channels.get(guild_id, {}).get(channel_id)

    def get_role(self, guild_id: int, role_id: int) -> RoleSnapshot | None:
        return self.roles.get(guild_id, {}).get(role_id)


def _short_error(exc: Exception) -> str:
    if isinstance(exc, discord.Forbidden):
        return "sem permissão"
    if isinstance(exc, discord.HTTPException):
        if exc.code in (30013, 30005):
            return "limite do Discord"
        return f"erro HTTP ({exc.status})"
    return "erro inesperado"


def _build_overwrites(
    guild: discord.Guild,
    raw_overwrites: list[tuple[int, bool, int, int]],
    role_id_map: dict[int, discord.Role],
) -> dict[discord.Role | discord.Member, discord.PermissionOverwrite]:
    result: dict[discord.Role | discord.Member, discord.PermissionOverwrite] = {}
    for target_id, is_role, allow_val, deny_val in raw_overwrites:
        target = role_id_map.get(target_id) or guild.get_role(target_id) if is_role else guild.get_member(target_id)
        if target is not None:
            result[target] = discord.PermissionOverwrite.from_pair(
                discord.Permissions(allow_val),
                discord.Permissions(deny_val),
            )
    return result


async def recover_deleted_items(
    guild: discord.Guild,
    deleted_channels: list[ChannelSnapshot],
    deleted_roles: list[RoleSnapshot],
) -> RecoveryReport:
    """Recria cargos e canais apagados durante um ataque Anti-Nuke."""
    report = RecoveryReport()
    role_id_map: dict[int, discord.Role] = {}
    cat_id_map: dict[int, discord.CategoryChannel] = {}
    reason = "Anti-Nuke Auto-Recovery: restauração automática."

    for r_snap in deleted_roles:
        try:
            new_role = await guild.create_role(
                name=r_snap.name,
                permissions=discord.Permissions(r_snap.permissions_value),
                color=discord.Color(r_snap.color_value),
                hoist=r_snap.hoist,
                mentionable=r_snap.mentionable,
                reason=reason,
            )
            role_id_map[r_snap.id] = new_role
            report.restored_roles.append(f"@{new_role.name}")
        except (discord.Forbidden, discord.HTTPException) as exc:
            report.failures.append(f"@{r_snap.name} — {_short_error(exc)}")

    categories = [c for c in deleted_channels if c.channel_type == discord.ChannelType.category]
    others = [c for c in deleted_channels if c.channel_type != discord.ChannelType.category]

    for c_snap in categories:
        try:
            overwrites = _build_overwrites(guild, c_snap.overwrites, role_id_map)
            cat = await guild.create_category(
                name=c_snap.name, overwrites=overwrites, position=c_snap.position, reason=reason
            )
            cat_id_map[c_snap.id] = cat
            report.restored_channels.append(f"{cat.name} (categoria)")
        except (discord.Forbidden, discord.HTTPException) as exc:
            report.failures.append(f"{c_snap.name} (categoria) — {_short_error(exc)}")

    for c_snap in others:
        try:
            overwrites = _build_overwrites(guild, c_snap.overwrites, role_id_map)
            category = cat_id_map.get(c_snap.category_id) or (
                guild.get_channel(c_snap.category_id) if c_snap.category_id else None
            )
            if not isinstance(category, discord.CategoryChannel):
                category = None
            if c_snap.channel_type in (discord.ChannelType.voice, discord.ChannelType.stage_voice):
                ch = await guild.create_voice_channel(
                    name=c_snap.name,
                    category=category,
                    overwrites=overwrites,
                    position=c_snap.position,
                    bitrate=c_snap.bitrate or 64000,
                    user_limit=c_snap.user_limit or 0,
                    reason=reason,
                )
            else:
                ch = await guild.create_text_channel(
                    name=c_snap.name,
                    category=category,
                    overwrites=overwrites,
                    topic=c_snap.topic,
                    position=c_snap.position,
                    nsfw=c_snap.nsfw,
                    slowmode_delay=c_snap.slowmode_delay,
                    reason=reason,
                )
            t_lbl = _CHANNEL_TYPE_LABELS.get(c_snap.channel_type, "canal")
            cat_lbl = (
                f" / {category.name}" if category else (f" / {c_snap.category_name}" if c_snap.category_name else "")
            )
            report.restored_channels.append(f"#{ch.name} ({t_lbl}{cat_lbl})")
        except (discord.Forbidden, discord.HTTPException) as exc:
            report.failures.append(f"#{c_snap.name} — {_short_error(exc)}")

    return report
