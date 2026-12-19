"""Registro e controle de módulos ativáveis/desativáveis por servidor no PontoBot."""

from __future__ import annotations

from dataclasses import dataclass

import discord

from pontobot.database.models import GuildModuleConfig


@dataclass(frozen=True, slots=True)
class ModuleDef:
    """Definição de um módulo do PontoBot."""

    key: str
    name: str
    description: str
    emoji: str
    field_name: str
    default: bool = True


MODULES: tuple[ModuleDef, ...] = (
    ModuleDef(
        key="security",
        name="Sistema de Segurança",
        description="Anti-Raid (Anti-Bot), Anti-Spam e Anti-Nuke automático",
        emoji="🛡️",
        field_name="mod_security_enabled",
    ),
    ModuleDef(
        key="tickets",
        name="Sistema de Tickets",
        description="Painel de atendimento, categorias e ranking de tickets",
        emoji="🎫",
        field_name="mod_tickets_enabled",
    ),
    ModuleDef(
        key="presence",
        name="Sistema de Presença",
        description="Registro de ponto (!ponto), relatórios e ranking de frequência",
        emoji="⏰",
        field_name="mod_presence_enabled",
    ),
    ModuleDef(
        key="welcome",
        name="Boas-vindas e Saídas",
        description="Mensagens automáticas de entrada e saída de membros",
        emoji="👋",
        field_name="mod_welcome_enabled",
    ),
    ModuleDef(
        key="recruitment",
        name="Recrutamento de Equipe",
        description="Formulários de candidatura e avaliação de novos membros da Equipe",
        emoji="📋",
        field_name="mod_recruitment_enabled",
    ),
)

MODULES_BY_KEY: dict[str, ModuleDef] = {m.key: m for m in MODULES}

_ALLOWED_FIELDS = frozenset(
    {
        "mod_security_enabled",
        "mod_tickets_enabled",
        "mod_presence_enabled",
        "mod_welcome_enabled",
        "mod_recruitment_enabled",
        "antiraid_channel_id",
        "raid_protection_enabled",
        "antiraid_punish_mode",
        "anti_spam_enabled",
        "antinuke_enabled",
        "antinuke_punish_mode",
        "antinuke_timeout_minutes",
        "antinuke_window_seconds",
        "antinuke_auto_recovery",
        "antinuke_log_channel_id",
        "antinuke_whitelist_users",
        "antinuke_whitelist_roles",
        "antinuke_action_limits",
        "welcome_channel_id",
        "leave_channel_id",
        "welcome_embed_color",
        "welcome_banner_url",
        "leave_embed_color",
        "leave_banner_url",
        "ticket_category_id",
        "ticket_support_role_id",
        "ticket_log_channel_id",
        "recruitment_team_role_id",
        "recruitment_approved_role_id",
        "recruitment_form_category_id",
        "recruitment_answers_channel_id",
        "recruitment_results_channel_id",
        "recruitment_roblox_enabled",
    }
)


_MODULE_CONFIG_CACHE: dict[int, GuildModuleConfig] = {}


def invalidate_module_config_cache(guild_id: int | None = None) -> None:
    """Limpa o cache de configuração de módulos de um servidor ou de todos."""
    if guild_id is None:
        _MODULE_CONFIG_CACHE.clear()
    else:
        _MODULE_CONFIG_CACHE.pop(guild_id, None)


async def get_guild_module_config(guild_id: int) -> GuildModuleConfig:
    """Retorna a configuração de módulos do servidor (com cache em memória)."""
    cached = _MODULE_CONFIG_CACHE.get(guild_id)
    if cached is not None:
        return cached
    config, _ = await GuildModuleConfig.get_or_create(guild_id=guild_id)
    _MODULE_CONFIG_CACHE[guild_id] = config
    return config


async def update_guild_module_config(guild_id: int, **kwargs: object) -> GuildModuleConfig:
    """Atualiza campos de configuração de módulos de forma segura."""
    invalid = set(kwargs) - _ALLOWED_FIELDS
    if invalid:
        raise ValueError(f"Campos não permitidos: {', '.join(sorted(invalid))}")
    config = await get_guild_module_config(guild_id)
    for key, value in kwargs.items():
        setattr(config, key, value)
    if kwargs:
        await config.save(update_fields=list(kwargs.keys()))
    _MODULE_CONFIG_CACHE[guild_id] = config
    return config


def get_module_state(config: GuildModuleConfig | None, module_key: str) -> bool:
    """Obtém o estado de um módulo a partir do objeto de configuração."""
    mod = MODULES_BY_KEY.get(module_key)
    if mod is None:
        return True
    if config is None:
        return mod.default
    return bool(getattr(config, mod.field_name, mod.default))


async def is_module_enabled(guild_id: int, module_key: str) -> bool:
    """Verifica no banco se o módulo está ativo para o servidor."""
    config = await get_guild_module_config(guild_id)
    return get_module_state(config, module_key)


async def set_module_enabled(guild_id: int, module_key: str, enabled: bool) -> bool:
    """Ativa ou desativa um módulo para o servidor."""
    mod = MODULES_BY_KEY.get(module_key)
    if mod is None:
        raise ValueError(f"Módulo desconhecido: {module_key}")
    await update_guild_module_config(guild_id, **{mod.field_name: enabled})
    return enabled


async def require_module_enabled(interaction: discord.Interaction, module_key: str) -> bool:
    """Garante que o módulo está ativo; caso contrário responde ao usuário e retorna False."""
    if not interaction.guild:
        return False
    if await is_module_enabled(interaction.guild.id, module_key):
        return True
    mod = MODULES_BY_KEY.get(module_key)
    label = f"{mod.emoji} **{mod.name}**" if mod else f"**{module_key}**"
    msg = (
        f"❌ O módulo {label} está **desativado** neste servidor.\n"
        "Um administrador pode ativá-lo em `/management` → **Módulos**."
    )
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)
    return False
