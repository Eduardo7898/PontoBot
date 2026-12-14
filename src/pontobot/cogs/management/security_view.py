"""View de configuração do Sistema de Segurança (Anti-Raid e Anti-Spam)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import get_guild_module_config, update_guild_module_config
from pontobot.utils.views import OwnedView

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
            placeholder="Canal de alertas Anti-Raid...",
            channel_types=[discord.ChannelType.text],
            row=0,
        )
        ch.callback = self._on_channel
        self.add_item(ch)

        back = discord.ui.Button(label="Voltar", style=discord.ButtonStyle.secondary, emoji="⬅️", row=2)
        back.callback = self._on_back
        self.add_item(back)

    async def _on_back(self, inter: discord.Interaction) -> None:
        from .views import ManagementPanelView

        if not inter.guild:
            return
        embed = await ManagementPanelView.build_home_embed(self.cog.bot, inter.guild)
        view = ManagementPanelView(self.cog, inter.user.id, self.lang)
        await inter.response.edit_message(embed=embed, view=view)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = await get_guild_module_config(guild.id)
        punish = "Expulsar bot e retirar cargos" if cfg.antiraid_punish_mode == "strip_roles" else "Apenas expulsar bot"
        embed = discord.Embed(title=f"🛡️ Sistema de Segurança | {guild.name}", color=get_system_color())
        embed.add_field(
            name="Configurações",
            value=(
                f"**Módulo:** {_fmt_toggle(cfg.mod_security_enabled)}\n"
                f"**Anti-Raid:** {_fmt_toggle(cfg.raid_protection_enabled)}\n"
                f"**Anti-Spam:** {_fmt_toggle(cfg.anti_spam_enabled)}\n"
                f"**Punição Anti-Raid:** `{punish}`\n"
                f"**Canal de Alertas:** {_fmt_ch(cfg.antiraid_channel_id)}"
            ),
            inline=False,
        )
        return embed

    async def _on_channel(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        cid = int(inter.data["values"][0])  # type: ignore[index]
        await update_guild_module_config(inter.guild.id, antiraid_channel_id=cid)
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
        sec = self.cog.bot.get_cog("Security")
        if sec and hasattr(sec, "invalidate_guild_cache"):
            sec.invalidate_guild_cache(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Alternar Punição", style=discord.ButtonStyle.secondary, emoji="⚖️", row=1)
    async def toggle_punish(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        mode = "kick_only" if cfg.antiraid_punish_mode == "strip_roles" else "strip_roles"
        await update_guild_module_config(inter.guild.id, antiraid_punish_mode=mode)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)
