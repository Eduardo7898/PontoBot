"""View de configuração do módulo Sistema de Presença no /management."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.cogs.attendance.migration import (
    migrate_guild_attendance_history,
    send_migrated_daily_presence_logs,
)
from pontobot.cogs.attendance.panel_view import PresencePanelView
from pontobot.cogs.attendance.runtime import (
    get_presence_log_channel_id,
    get_presence_panel_color,
    is_history_migrated,
    parse_hex_color,
    save_presence_runtime,
    set_history_migrated,
)
from pontobot.database.models import Attendance, Guild, Member
from pontobot.utils.modules import get_guild_module_config, set_module_enabled

from .module_views import _BaseModuleSubView, _fmt_ch, _fmt_toggle

if TYPE_CHECKING:
    from .cog import Management


class PresenceColorModal(discord.ui.Modal, title="Cor do Painel e Logs de Presença"):
    color_input = discord.ui.TextInput(
        label="Cor do Sistema de Presença (HEX)",
        placeholder="Ex: #5865F2 ou 5865F2",
        required=True,
        max_length=12,
    )

    def __init__(self, parent_view: PresenceConfigView, guild_id: int) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.color_input.default = f"#{get_presence_panel_color(guild_id):06X}"

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        parsed = parse_hex_color(self.color_input.value)
        if parsed is None:
            return await interaction.response.send_message(
                "⚠️ Cor inválida. Use um código hexadecimal como `#5865F2` ou `5865F2`.",
                ephemeral=True,
            )
        save_presence_runtime(interaction.guild.id, panel_color=parsed)
        await interaction.response.edit_message(
            embed=await self.parent_view.build_embed(interaction.guild),
            view=self.parent_view,
        )


class PresenceConfigView(_BaseModuleSubView):
    """Configurações do módulo Sistema de Presença."""

    def __init__(self, cog: Management, owner_id: int) -> None:
        super().__init__(cog, owner_id)
        ch_sel = discord.ui.ChannelSelect(
            placeholder="Selecione o Canal do Painel de Ponto...",
            channel_types=[discord.ChannelType.text],
            row=0,
        )
        log_sel = discord.ui.ChannelSelect(
            placeholder="Selecione o Canal de Logs de Presença...",
            channel_types=[discord.ChannelType.text],
            row=1,
        )
        role_sel = discord.ui.RoleSelect(
            placeholder="Selecione o Cargo Especial (Isento)...",
            row=2,
        )
        ch_sel.callback = self._on_channel
        log_sel.callback = self._on_log_channel
        role_sel.callback = self._on_role
        self.add_item(ch_sel)
        self.add_item(log_sel)
        self.add_item(role_sel)
        self._add_back_btn(row=4)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        mod_cfg = await get_guild_module_config(guild.id)
        guild_data = await Guild.get_or_none(guild_id=guild.id)
        members_count = await Member.filter(guild_id=guild.id).count()
        records_count = await Attendance.filter(member__guild_id=guild.id).count()

        clock_ch = _fmt_ch(guild_data.clock_channel_id) if guild_data else "`Use /setup_pontobot`"
        log_ch = _fmt_ch(get_presence_log_channel_id(guild.id))
        panel_color = get_presence_panel_color(guild.id)
        special_role = f"<@&{guild_data.special_role_id}>" if guild_data else "`Use /setup_pontobot`"
        tz_str = guild_data.timezone if guild_data else "America/Sao_Paulo"

        embed = discord.Embed(title=f"⏰ Sistema de Presença | {guild.name}", color=panel_color)
        embed.add_field(
            name="Configurações",
            value=(
                f"**Módulo:** {_fmt_toggle(mod_cfg.mod_presence_enabled)}\n"
                f"📍 **Canal de Ponto:** {clock_ch}\n"
                f"📜 **Canal de Logs:** {log_ch}\n"
                f"🎨 **Cor (Painel e Logs):** `#{panel_color:06X}`\n"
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
        self.cog.bot.db.invalidate_guild_cache(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_log_channel(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        cid = int(inter.data["values"][0])  # type: ignore[index]
        save_presence_runtime(inter.guild.id, log_channel_id=cid)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_role(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        guild_data = await Guild.get_or_none(guild_id=inter.guild.id)
        if not guild_data:
            return await inter.response.send_message("⚠️ Execute `/setup_pontobot` primeiro.", ephemeral=True)
        guild_data.special_role_id = int(inter.data["values"][0])  # type: ignore[index]
        await guild_data.save(update_fields=["special_role_id"])
        self.cog.bot.db.invalidate_guild_cache(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Alternar Módulo", style=discord.ButtonStyle.primary, emoji="⏰", row=3)
    async def toggle_module(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        await set_module_enabled(inter.guild.id, "presence", not cfg.mod_presence_enabled)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Editar Cor", style=discord.ButtonStyle.primary, emoji="🎨", row=3)
    async def edit_color(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            await inter.response.send_modal(PresenceColorModal(self, inter.guild.id))

    @discord.ui.button(label="Enviar Painel", style=discord.ButtonStyle.success, emoji="📨", row=3)
    async def send_panel(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        guild_data = await Guild.get_or_none(guild_id=inter.guild.id)
        if not guild_data:
            return await inter.response.send_message("⚠️ Execute `/setup_pontobot` primeiro.", ephemeral=True)
        ch = inter.guild.get_channel(guild_data.clock_channel_id)
        if not isinstance(ch, discord.TextChannel):
            return await inter.response.send_message(
                "❌ Canal de ponto inválido. Selecione um canal de texto acima.", ephemeral=True
            )
        try:
            await ch.send(view=PresencePanelView.for_guild(inter.guild))
        except discord.Forbidden:
            return await inter.response.send_message(
                f"❌ Sem permissão para enviar o painel em {ch.mention}.", ephemeral=True
            )
        await inter.response.send_message(
            f"✅ Painel de Registro e Bate-Ponto enviado em {ch.mention}!", ephemeral=True
        )

    @discord.ui.button(label="Migrar Histórico", style=discord.ButtonStyle.secondary, emoji="🔄", row=3)
    async def migrate_history(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        guild_data = await Guild.get_or_none(guild_id=inter.guild.id)
        if not guild_data:
            return await inter.response.send_message("⚠️ Execute `/setup_pontobot` primeiro.", ephemeral=True)
        await inter.response.defer(ephemeral=True)
        already_migrated = is_history_migrated(inter.guild.id)
        total_members, existing_records, recovered = await migrate_guild_attendance_history(
            self.cog.bot, inter.guild, guild_data
        )
        sent_days = await send_migrated_daily_presence_logs(
            self.cog.bot, inter.guild, guild_data, refresh_existing=recovered > 0
        )
        await inter.edit_original_response(embed=await self.build_embed(inter.guild), view=self)
        if already_migrated and recovered == 0 and sent_days == 0:
            return await inter.followup.send(
                "📋 Os dados e logs deste servidor já foram migrados anteriormente. Nenhuma duplicação foi feita.",
                ephemeral=True,
            )
        set_history_migrated(inter.guild.id, True)
        await inter.followup.send(
            f"✅ Migração concluída!\n"
            f"• **Membros registrados:** `{total_members}`\n"
            f"• **Registros preservados no banco:** `{existing_records}`\n"
            f"• **Novos registros recuperados do canal:** `{recovered}`\n"
            f"• **Logs diários enviados no canal de logs:** `{sent_days}`",
            ephemeral=True,
        )
