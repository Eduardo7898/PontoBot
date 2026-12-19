"""View de configuração do Sistema de Segurança (Anti-Raid, Anti-Spam e Anti-Nuke)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.cogs.security.antinuke_helpers import (
    ANTINUKE_PUNISH_LABELS,
    DEFAULT_ANTINUKE_TIMEOUT_MINUTES,
    DEFAULT_ANTINUKE_WINDOW,
    parse_id_list,
)
from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import get_guild_module_config, update_guild_module_config
from pontobot.utils.views import OwnedView

from .security_modals import AntiNukeParamsModal, AntiNukeWhitelistModal

if TYPE_CHECKING:
    from .cog import Management

VIEW_TIMEOUT = 300


def _fmt_toggle(val: bool) -> str:
    return "🟢 **Ativo**" if val else "🔴 **Desativado**"


def _fmt_ch(cid: int | None) -> str:
    return f"<#{cid}>" if cid else "`Não definido`"


class SecurityConfigView(OwnedView):
    """Configurações do módulo Sistema de Segurança."""

    def __init__(self, cog: Management, owner_id: int, lang: str) -> None:
        super().__init__(owner_id=owner_id, timeout=VIEW_TIMEOUT)
        self.cog = cog
        self.lang = lang
        ch = discord.ui.ChannelSelect(
            placeholder="Canal de alertas de Segurança...",
            channel_types=[discord.ChannelType.text],
            row=0,
        )
        ch.callback = self._on_channel
        self.add_item(ch)

        back = discord.ui.Button(label="Voltar", style=discord.ButtonStyle.secondary, emoji="⬅️", row=3)
        back.callback = self._on_back
        self.add_item(back)

    async def _on_back(self, inter: discord.Interaction) -> None:
        from .views import ManagementView

        await inter.response.edit_message(
            embed=self.cog.get_main_embed(lang=self.lang),
            view=ManagementView(self.cog, owner_id=self.owner_id, lang=self.lang),
        )
        self.stop()

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = await get_guild_module_config(guild.id)
        punish = "Expulsar bot e retirar cargos" if cfg.antiraid_punish_mode == "strip_roles" else "Apenas expulsar bot"
        nuke_punish = ANTINUKE_PUNISH_LABELS.get(cfg.antinuke_punish_mode, cfg.antinuke_punish_mode)
        win_s = cfg.antinuke_window_seconds or DEFAULT_ANTINUKE_WINDOW
        tout_m = cfg.antinuke_timeout_minutes or DEFAULT_ANTINUKE_TIMEOUT_MINUTES
        wl_users = len(parse_id_list(cfg.antinuke_whitelist_users))
        wl_roles = len(parse_id_list(cfg.antinuke_whitelist_roles))

        embed = discord.Embed(title=f"🛡️ Sistema de Segurança | {guild.name}", color=get_system_color())
        embed.add_field(
            name="Configurações Gerais",
            value=(
                f"**Módulo:** {_fmt_toggle(cfg.mod_security_enabled)}\n"
                f"**Anti-Raid:** {_fmt_toggle(cfg.raid_protection_enabled)}\n"
                f"**Anti-Spam:** {_fmt_toggle(cfg.anti_spam_enabled)}\n"
                f"**Punição Anti-Raid:** `{punish}`\n"
                f"**Canal de Alertas:** {_fmt_ch(cfg.antiraid_channel_id)}"
            ),
            inline=False,
        )
        embed.add_field(
            name="Configurações Anti-Nuke",
            value=(
                f"**Anti-Nuke:** {_fmt_toggle(cfg.antinuke_enabled)}\n"
                f"**Auto-Recovery:** {_fmt_toggle(cfg.antinuke_auto_recovery)}\n"
                f"**Punição Anti-Nuke:** `{nuke_punish}` (`{tout_m} min` se timeout)\n"
                f"**Janela:** `{win_s}s` • **Whitelist:** `{wl_users}` usuário(s), `{wl_roles}` cargo(s)"
            ),
            inline=False,
        )
        return embed

    def _invalidate_caches(self, guild_id: int) -> None:
        for cog_name in ("Security", "AntiNuke"):
            cog = self.cog.bot.get_cog(cog_name)
            if cog and hasattr(cog, "invalidate_guild_cache"):
                cog.invalidate_guild_cache(guild_id)

    async def _on_channel(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        cid = int(inter.data["values"][0])  # type: ignore[index]
        await update_guild_module_config(inter.guild.id, antiraid_channel_id=cid)
        self._invalidate_caches(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Alternar Anti-Raid", style=discord.ButtonStyle.primary, emoji="🛡️", row=1)
    async def toggle_raid(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await update_guild_module_config(inter.guild.id, raid_protection_enabled=not cfg.raid_protection_enabled)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Alternar Anti-Spam", style=discord.ButtonStyle.primary, emoji="🚫", row=1)
    async def toggle_spam(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await update_guild_module_config(inter.guild.id, anti_spam_enabled=not cfg.anti_spam_enabled)
        self._invalidate_caches(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Alternar Anti-Nuke", style=discord.ButtonStyle.primary, emoji="🚨", row=1)
    async def toggle_nuke(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await update_guild_module_config(inter.guild.id, antinuke_enabled=not cfg.antinuke_enabled)
        self._invalidate_caches(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Punição Anti-Raid", style=discord.ButtonStyle.secondary, emoji="⚖️", row=1)
    async def toggle_punish(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        mode = "kick_only" if cfg.antiraid_punish_mode == "strip_roles" else "strip_roles"
        await update_guild_module_config(inter.guild.id, antiraid_punish_mode=mode)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Punição Anti-Nuke", style=discord.ButtonStyle.secondary, emoji="🔨", row=2)
    async def toggle_nuke_punish(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        next_mode = "timeout" if cfg.antinuke_punish_mode == "strip_roles" else "strip_roles"
        await update_guild_module_config(inter.guild.id, antinuke_punish_mode=next_mode)
        self._invalidate_caches(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Auto-Recovery", style=discord.ButtonStyle.secondary, emoji="♻️", row=2)
    async def toggle_recovery(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await update_guild_module_config(inter.guild.id, antinuke_auto_recovery=not cfg.antinuke_auto_recovery)
        self._invalidate_caches(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Parâmetros Anti-Nuke", style=discord.ButtonStyle.secondary, emoji="⚙️", row=2)
    async def open_params(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await inter.response.send_modal(
            AntiNukeParamsModal(
                self,
                cfg.antinuke_window_seconds or DEFAULT_ANTINUKE_WINDOW,
                cfg.antinuke_timeout_minutes or DEFAULT_ANTINUKE_TIMEOUT_MINUTES,
                cfg.antinuke_action_limits,
            )
        )

    @discord.ui.button(label="Whitelist Anti-Nuke", style=discord.ButtonStyle.secondary, emoji="📋", row=2)
    async def open_whitelist(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await inter.response.send_modal(
            AntiNukeWhitelistModal(self, cfg.antinuke_whitelist_users, cfg.antinuke_whitelist_roles)
        )
