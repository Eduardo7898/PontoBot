"""View de gerenciamento do módulo Sistema de Tickets."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.cogs.tickets.helpers import (
    get_runtime_settings,
    parse_id,
    set_ticket_type_category,
)
from pontobot.cogs.tickets.options import build_ticket_select_options, get_ticket_options
from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import get_guild_module_config, update_guild_module_config

from .module_views import _BaseModuleSubView, _fmt_ch, _fmt_toggle
from .ticket_modal import TicketOptionsManagerView, TicketPanelTextModal

if TYPE_CHECKING:
    from .cog import Management


def _fmt_role(rid: int | None) -> str:
    return f"<@&{rid}>" if rid else "`Não definido`"


class TicketsConfigView(_BaseModuleSubView):
    """Configurações do módulo Sistema de Tickets."""

    def __init__(self, cog: Management, owner_id: int, guild_id: int | None = None) -> None:
        super().__init__(cog, owner_id)
        opts = build_ticket_select_options(guild_id)
        self.selected_type = opts[0].value if opts else "duvidas"
        t_sel = discord.ui.Select(placeholder="Selecione um botão/categoria para vincular...", options=opts, row=0)
        c_sel = discord.ui.ChannelSelect(
            placeholder="Categoria para o tipo selecionado...", channel_types=[discord.ChannelType.category], row=1
        )
        r_sel = discord.ui.RoleSelect(placeholder="Cargo de Suporte...", row=2)
        l_sel = discord.ui.ChannelSelect(
            placeholder="Canal de Logs/Ranking de Tickets...", channel_types=[discord.ChannelType.text], row=3
        )
        t_sel.callback, c_sel.callback, r_sel.callback, l_sel.callback = (
            self._on_type,
            self._on_cat,
            self._on_role,
            self._on_log,
        )
        for item in (t_sel, c_sel, r_sel, l_sel):
            self.add_item(item)
        self._add_back_btn(row=4)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = await get_guild_module_config(guild.id)
        rt = get_runtime_settings(guild.id)
        cats = rt.get("ticket_categories", {})
        options = get_ticket_options(guild.id)
        cat_lines = [
            f"{(o.get('emoji') or '🎫')} **{o['label']}:** {_fmt_ch(parse_id(cats.get(o['value'])))}" for o in options
        ]
        custom_desc = rt.get("panel_desc")
        desc_status = "Personalizado" if isinstance(custom_desc, str) and custom_desc.strip() else "Padrão"
        embed = discord.Embed(title=f"🎫 Sistema de Tickets | {guild.name}", color=get_system_color())
        embed.add_field(
            name="Configurações",
            value=(
                f"**Módulo:** {_fmt_toggle(cfg.mod_tickets_enabled)}\n"
                f"**Cargo de Suporte:** {_fmt_role(cfg.ticket_support_role_id)}\n"
                f"**Canal de Logs:** {_fmt_ch(cfg.ticket_log_channel_id)}\n"
                f"**Texto Central:** `{desc_status}`\n\n" + "\n".join(cat_lines)
            ),
            inline=False,
        )
        return embed

    @discord.ui.button(label="Texto Central", style=discord.ButtonStyle.primary, emoji="📝", row=4)
    async def edit_panel_text(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            await inter.response.send_modal(TicketPanelTextModal(self, inter.guild.id))

    @discord.ui.button(label="Gerenciar Botões", style=discord.ButtonStyle.primary, emoji="🔘", row=4)
    async def manage_options(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            view = TicketOptionsManagerView(self, owner_id=self.owner_id, guild_id=inter.guild.id)
            await inter.response.edit_message(embed=await view.build_embed(inter.guild), view=view)

    async def _on_type(self, inter: discord.Interaction) -> None:
        self.selected_type = inter.data["values"][0]  # type: ignore[index]
        await inter.response.send_message(
            f"Tipo selecionado: `{self.selected_type}`. Agora escolha a categoria abaixo.", ephemeral=True
        )

    async def _on_cat(self, inter: discord.Interaction) -> None:
        if inter.guild:
            cid = int(inter.data["values"][0])  # type: ignore[index]
            set_ticket_type_category(inter.guild.id, self.selected_type, cid)
            await update_guild_module_config(inter.guild.id, ticket_category_id=cid)
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_role(self, inter: discord.Interaction) -> None:
        if inter.guild:
            await update_guild_module_config(inter.guild.id, ticket_support_role_id=int(inter.data["values"][0]))  # type: ignore[index]
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_log(self, inter: discord.Interaction) -> None:
        if inter.guild:
            await update_guild_module_config(inter.guild.id, ticket_log_channel_id=int(inter.data["values"][0]))  # type: ignore[index]
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)
