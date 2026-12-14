"""View de configuração do módulo Sistema de Presença no /management."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.database.models import Attendance, Guild, Member
from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import get_guild_module_config, set_module_enabled

from .module_views import _BaseModuleSubView, _fmt_ch, _fmt_toggle

if TYPE_CHECKING:
    from .cog import Management


class PresenceConfigView(_BaseModuleSubView):
    """Configurações do módulo Sistema de Presença."""

    def __init__(self, cog: Management, owner_id: int, lang: str) -> None:
        super().__init__(cog, owner_id, lang)
        ch_sel = discord.ui.ChannelSelect(
            placeholder="Selecione o Canal de Ponto (!ponto)...",
            channel_types=[discord.ChannelType.text],
            row=0,
        )
        role_sel = discord.ui.RoleSelect(
            placeholder="Selecione o Cargo Especial (Isento)...",
            row=1,
        )
        ch_sel.callback = self._on_channel
        role_sel.callback = self._on_role
        self.add_item(ch_sel)
        self.add_item(role_sel)
        self._add_back_btn(row=2)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        mod_cfg = await get_guild_module_config(guild.id)
        guild_data = await Guild.get_or_none(guild_id=guild.id)
        members_count = await Member.filter(guild_id=guild.id).count()
        records_count = await Attendance.filter(member__guild_id=guild.id).count()

        clock_ch = _fmt_ch(guild_data.clock_channel_id) if guild_data else "`Use /setup_pontobot`"
        special_role = f"<@&{guild_data.special_role_id}>" if guild_data else "`Use /setup_pontobot`"
        tz_str = guild_data.timezone if guild_data else "America/Sao_Paulo"

        embed = discord.Embed(title=f"⏰ Sistema de Presença | {guild.name}", color=get_system_color())
        embed.add_field(
            name="Configurações",
            value=(
                f"**Módulo:** {_fmt_toggle(mod_cfg.mod_presence_enabled)}\n"
                f"📍 **Canal de Ponto:** {clock_ch}\n"
                f"✨ **Cargo Especial (Isento):** {special_role}\n"
                f"🕒 **Fuso Horário:** `{tz_str}`\n"
                f"👥 **Membros Registrados:** `{members_count}`\n"
                f"📝 **Registros de Ponto:** `{records_count}`"
            ),
            inline=False,
        )
        return embed

    async def _on_channel(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        guild_data = await Guild.get_or_none(guild_id=inter.guild.id)
        if not guild_data:
            return await inter.response.send_message("⚠️ Execute `/setup_pontobot` primeiro.", ephemeral=True)
        guild_data.clock_channel_id = int(inter.data["values"][0])  # type: ignore[index]
        await guild_data.save(update_fields=["clock_channel_id"])
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_role(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        guild_data = await Guild.get_or_none(guild_id=inter.guild.id)
        if not guild_data:
            return await inter.response.send_message("⚠️ Execute `/setup_pontobot` primeiro.", ephemeral=True)
        guild_data.special_role_id = int(inter.data["values"][0])  # type: ignore[index]
        await guild_data.save(update_fields=["special_role_id"])
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Alternar Módulo", style=discord.ButtonStyle.primary, emoji="⏰", row=2)
    async def toggle_module(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await set_module_enabled(inter.guild.id, "presence", not cfg.mod_presence_enabled)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)
