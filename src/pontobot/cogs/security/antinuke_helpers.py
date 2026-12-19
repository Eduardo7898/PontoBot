"""Funções auxiliares e constantes do sistema Anti-Nuke."""

from __future__ import annotations

import contextlib
import json
from collections import deque
from dataclasses import dataclass
from datetime import timedelta

import discord

DEFAULT_ANTINUKE_WINDOW = 10
DEFAULT_ANTINUKE_TIMEOUT_MINUTES = 30
ANTINUKE_AUDIT_MAX_AGE = 5.0
ANTINUKE_PUNISH_COOLDOWN = 15.0

ANTINUKE_THRESHOLDS: dict[str, int] = {
    "channel_delete": 3,
    "channel_create": 3,
    "role_delete": 3,
    "role_create": 3,
    "member_ban": 3,
    "member_kick": 3,
    "webhook_create": 3,
    "role_admin_grant": 2,
}

ANTINUKE_ACTION_LABELS: dict[str, str] = {
    "channel_delete": "Exclusão em massa de canais",
    "channel_create": "Criação em massa de canais",
    "role_delete": "Exclusão em massa de cargos",
    "role_create": "Criação em massa de cargos",
    "member_ban": "Banimento em massa de membros",
    "member_kick": "Expulsão em massa de membros",
    "webhook_create": "Criação em massa de webhooks",
    "role_admin_grant": "Concessão indevida de permissão Administrador",
}

ANTINUKE_PUNISH_LABELS: dict[str, str] = {
    "strip_roles": "Retirar cargos",
    "timeout": "Timeout",
}


@dataclass(slots=True)
class AntiNukeSettings:
    enabled: bool
    punish_mode: str
    timeout_minutes: int
    window_seconds: int
    auto_recovery: bool
    log_channel_id: int | None
    whitelist_users: set[int]
    whitelist_roles: set[int]
    limits: dict[str, int]


def build_antinuke_settings(cfg: object) -> AntiNukeSettings:
    """Constrói AntiNukeSettings a partir de GuildModuleConfig."""
    return AntiNukeSettings(
        enabled=bool(cfg.mod_security_enabled and cfg.antinuke_enabled),
        punish_mode=cfg.antinuke_punish_mode or "strip_roles",
        timeout_minutes=max(1, int(cfg.antinuke_timeout_minutes or DEFAULT_ANTINUKE_TIMEOUT_MINUTES)),
        window_seconds=max(3, int(cfg.antinuke_window_seconds or DEFAULT_ANTINUKE_WINDOW)),
        auto_recovery=bool(cfg.antinuke_auto_recovery),
        log_channel_id=cfg.antinuke_log_channel_id or cfg.antiraid_channel_id,
        whitelist_users=set(parse_id_list(cfg.antinuke_whitelist_users)),
        whitelist_roles=set(parse_id_list(cfg.antinuke_whitelist_roles)),
        limits=parse_action_limits(cfg.antinuke_action_limits),
    )


def parse_id_list(raw: str | None) -> list[int]:
    """Converte JSON de lista de IDs em lista de inteiros."""
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [int(x) for x in data if str(x).isdigit()]
    except (ValueError, TypeError):
        pass
    return []


def parse_action_limits(raw: str | None) -> dict[str, int]:
    """Mescla limites customizados (JSON) com os limites padrão por ação."""
    limits = dict(ANTINUKE_THRESHOLDS)
    if not raw:
        return limits
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            for key, val in data.items():
                if key in limits and isinstance(val, int) and val >= 1:
                    limits[key] = val
    except (ValueError, TypeError):
        pass
    return limits


async def resolve_audit_executor(
    guild: discord.Guild,
    action: discord.AuditLogAction,
    *,
    target_id: int | None = None,
    seen_entry_ids: deque[int] | None = None,
    max_age_seconds: float = ANTINUKE_AUDIT_MAX_AGE,
) -> tuple[discord.abc.User | None, discord.AuditLogEntry | None]:
    """Busca o responsável nos Audit Logs aceitando apenas entradas recentes (< max_age_seconds)."""
    now = discord.utils.utcnow()
    try:
        async for entry in guild.audit_logs(limit=6, action=action):
            if seen_entry_ids is not None and entry.id in seen_entry_ids:
                continue
            if (now - entry.created_at).total_seconds() >= max_age_seconds:
                continue
            if target_id is not None and (not entry.target or entry.target.id != target_id):
                continue
            if seen_entry_ids is not None:
                seen_entry_ids.append(entry.id)
            return entry.user, entry
    except (discord.Forbidden, discord.HTTPException):
        pass
    return None, None


async def strip_member_roles_tracked(
    member: discord.Member,
    guild: discord.Guild,
    reason: str,
) -> tuple[list[int], list[str]]:
    """Remove cargos removíveis preservando @everyone, gerenciados e acima do bot."""
    keep: list[discord.Role] = []
    removed_ids: list[int] = []
    above_bot: list[str] = []

    for role in member.roles:
        if role.is_default() or role.managed:
            keep.append(role)
        elif guild.me is not None and role >= guild.me.top_role:
            keep.append(role)
            above_bot.append(role.name)
        else:
            removed_ids.append(role.id)

    if not removed_ids:
        return [], above_bot

    try:
        await member.edit(roles=keep, reason=reason)
        return removed_ids, above_bot
    except (discord.Forbidden, discord.HTTPException):
        return [], above_bot


async def apply_antinuke_punishment(
    executor: discord.abc.User,
    guild: discord.Guild,
    punish_mode: str,
    timeout_minutes: int,
    reason: str,
) -> tuple[str, list[int], bool]:
    """Aplica a punição configurada (strip_roles ou timeout) e retorna (detalhe, cargos_removidos, timeout_ok)."""
    if executor.id == guild.owner_id:
        return "Não foi possível punir o dono do servidor.", [], False

    member: discord.Member | None = executor if isinstance(executor, discord.Member) else guild.get_member(executor.id)
    if member is None:
        with contextlib.suppress(discord.NotFound, discord.Forbidden, discord.HTTPException):
            member = await guild.fetch_member(executor.id)

    if member is None:
        return "Infrator não encontrado no servidor para aplicar punição.", [], False

    if punish_mode == "timeout":
        if member.bot:
            removed_ids, above_bot = await strip_member_roles_tracked(member, guild, reason)
            above_note = f" (cargo(s) acima do bot: {', '.join(above_bot)})" if above_bot else ""
            if removed_ids:
                return f"Bot infrator teve **{len(removed_ids)} cargo(s)** removidos{above_note}.", removed_ids, False
            return f"Bot infrator não pode receber timeout{above_note}.", [], False

        removed_ids: list[int] = []
        above_note = ""
        if member.guild_permissions.administrator:
            removed_ids, above_bot = await strip_member_roles_tracked(member, guild, reason)
            if above_bot:
                above_note = f" (cargo(s) acima do bot não removidos: {', '.join(above_bot)})"

        try:
            await member.timeout(timedelta(minutes=max(1, timeout_minutes)), reason=reason)
            if removed_ids:
                return (
                    (
                        f"Teve **{len(removed_ids)} cargo(s)** removidos (Admin) e recebeu "
                        f"**timeout de {timeout_minutes} min**{above_note}."
                    ),
                    removed_ids,
                    True,
                )
            return f"Recebeu **timeout de {timeout_minutes} min**{above_note}.", [], True
        except (discord.Forbidden, discord.HTTPException):
            if removed_ids:
                return (
                    (f"Teve **{len(removed_ids)} cargo(s)** removidos, mas falhou ao aplicar timeout{above_note}."),
                    removed_ids,
                    False,
                )
            return (f"Não foi possível aplicar timeout (verifique permissões/hierarquia){above_note}."), [], False

    removed_ids, above_bot = await strip_member_roles_tracked(member, guild, reason)
    above_note = f" (cargo(s) acima do bot não removidos: {', '.join(above_bot)})" if above_bot else ""
    if removed_ids:
        return f"Teve **{len(removed_ids)} cargo(s) removíveis** retirados{above_note}.", removed_ids, False
    return f"Não foi possível retirar cargos (verifique a hierarquia do bot){above_note}.", [], False


def build_antinuke_log_description(
    executor: discord.abc.User,
    action_key: str,
    count: int,
    window_seconds: int,
    target_desc: str,
    punish_detail: str,
    recovery_summary: str | None = None,
) -> str:
    """Monta a descrição formatada para o alerta visual V2 de Anti-Nuke."""
    label = ANTINUKE_ACTION_LABELS.get(action_key, action_key)
    lines = [
        f"• **Responsável:** {executor.mention} (`{executor.id}`)",
        f"• **Ação Detectada:** {label} (`{count}x` em `{window_seconds}s`)",
        f"• **Último Alvo:** {target_desc}",
        f"• **Medida Aplicada:** {punish_detail}",
    ]
    if recovery_summary:
        lines.append(f"• **Itens Restaurados:** {recovery_summary}")
    return "\n".join(lines)
