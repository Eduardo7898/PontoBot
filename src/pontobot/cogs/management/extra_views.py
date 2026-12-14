"""Views de gerenciamento de Tickets e Recrutamento de Equipe."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.cogs.recruitment.helpers import DEFAULT_PANEL_COLOR, get_recruitment_runtime, save_recruitment_runtime
from pontobot.cogs.recruitment.views import PainelEquipeLayout
from pontobot.cogs.tickets.helpers import (
    get_runtime_settings,
    parse_id,
    set_ticket_type_category,
)
from pontobot.cogs.tickets.options import build_ticket_select_options, get_ticket_options
from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import get_guild_module_config, update_guild_module_config

from .module_views import _BaseModuleSubView, _fmt_ch, _fmt_toggle
from .recruitment_modal import QuestionsManagerView, RecruitmentPanelModal
from .ticket_modal import TicketOptionsManagerView, TicketPanelTextModal

if TYPE_CHECKING:
    from .cog import Management


def _fmt_role(rid: int | None) -> str:
    return f"<@&{rid}>" if rid else "`Não definido`"


class TicketsConfigView(_BaseModuleSubView):
    """Configurações do módulo Sistema de Tickets."""

    def __init__(self, cog: Management, owner_id: int, lang: str, guild_id: int | None = None) -> None:
        super().__init__(cog, owner_id, lang)
        opts = build_ticket_select_options(guild_id)
        self.selected_type = opts[0].value if opts else "duvidas"
        t_sel = discord.ui.Select(placeholder="Selecione um botão/categoria para vincular...", options=opts, row=0)
        c_sel = discord.ui.ChannelSelect(placeholder="Categoria para o tipo selecionado...", channel_types=[discord.ChannelType.category], row=1)
        r_sel = discord.ui.RoleSelect(placeholder="Cargo de Suporte...", row=2)
        l_sel = discord.ui.ChannelSelect(placeholder="Canal de Logs/Ranking de Tickets...", channel_types=[discord.ChannelType.text], row=3)
        t_sel.callback, c_sel.callback, r_sel.callback, l_sel.callback = self._on_type, self._on_cat, self._on_role, self._on_log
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
            f"{(o.get('emoji') or '🎫')} **{o['label']}:** {_fmt_ch(parse_id(cats.get(o['value'])))}"
            for o in options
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
        await inter.response.send_message(f"Tipo selecionado: `{self.selected_type}`. Agora escolha a categoria abaixo.", ephemeral=True)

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


class RecruitmentConfigView(_BaseModuleSubView):
    """Configurações completas do módulo Recrutamento de Equipe."""

    def __init__(self, cog: Management, owner_id: int, lang: str) -> None:
        super().__init__(cog, owner_id, lang)
        self.channel_target = "panel"
        ch_type = discord.ui.Select(
            placeholder="Escolha qual canal deseja configurar...",
            options=[
                discord.SelectOption(label="Canal do Painel (envio)", value="panel", emoji="📨"),
                discord.SelectOption(label="Canal de Respostas (fichas)", value="answers", emoji="📥"),
                discord.SelectOption(label="Canal de Resultados", value="results", emoji="📢"),
            ],
            row=0,
        )
        ch_sel = discord.ui.ChannelSelect(placeholder="Selecione o canal de texto...", channel_types=[discord.ChannelType.text], row=1)
        cat_sel = discord.ui.ChannelSelect(placeholder="Categoria dos formulários...", channel_types=[discord.ChannelType.category], row=2)
        role_sel = discord.ui.RoleSelect(placeholder="Cargo entregue ao Aprovado na Equipe...", row=3)
        ch_type.callback, ch_sel.callback, cat_sel.callback, role_sel.callback = self._on_ch_type, self._on_ch_sel, self._on_cat, self._on_role
        for item in (ch_type, ch_sel, cat_sel, role_sel):
            self.add_item(item)
        self._add_back_btn(row=4)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = await get_guild_module_config(guild.id)
        rt = get_recruitment_runtime(guild.id)
        color = rt.get("panel_color") if isinstance(rt.get("panel_color"), int) else DEFAULT_PANEL_COLOR
        panel_ch = parse_id(rt.get("panel_channel_id"))
        custom_txt = rt.get("panel_text")
        txt_status = "Personalizado" if isinstance(custom_txt, str) and custom_txt.strip() else "Padrão"
        embed = discord.Embed(
            title=f"📋 Recrutamento de Equipe | {guild.name}",
            description="Perguntas e respostas são gerenciadas via JSON (`questions.json`).",
            color=color,
        )
        embed.add_field(
            name="Configurações",
            value=(
                f"**Módulo:** {_fmt_toggle(cfg.mod_recruitment_enabled)}\n"
                f"📨 **Canal do Painel:** {_fmt_ch(panel_ch)}\n"
                f"📥 **Canal de Respostas:** {_fmt_ch(cfg.recruitment_answers_channel_id)}\n"
                f"📢 **Canal de Resultados:** {_fmt_ch(cfg.recruitment_results_channel_id)}\n"
                f"📁 **Categoria dos Formulários:** {_fmt_ch(cfg.recruitment_form_category_id)}\n"
                f"👀 **Cargo dos Avaliadores:** {_fmt_role(cfg.recruitment_team_role_id)}\n"
                f"🎖️ **Cargo do Aprovado:** {_fmt_role(cfg.recruitment_approved_role_id)}\n"
                f"🎨 **Cor / Texto Painel:** `#{color:06X}` • `{txt_status}`\n"
                f"🎮 **Verificação Roblox:** {_fmt_toggle(cfg.recruitment_roblox_enabled)}"
            ),
            inline=False,
        )
        return embed

    async def _on_ch_type(self, inter: discord.Interaction) -> None:
        self.channel_target = inter.data["values"][0]  # type: ignore[index]
        await inter.response.defer()

    async def _on_ch_sel(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        cid = int(inter.data["values"][0])  # type: ignore[index]
        if self.channel_target == "panel":
            save_recruitment_runtime(inter.guild.id, panel_channel_id=cid)
        elif self.channel_target == "answers":
            await update_guild_module_config(inter.guild.id, recruitment_answers_channel_id=cid)
        else:
            await update_guild_module_config(inter.guild.id, recruitment_results_channel_id=cid)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_cat(self, inter: discord.Interaction) -> None:
        if inter.guild:
            await update_guild_module_config(inter.guild.id, recruitment_form_category_id=int(inter.data["values"][0]))  # type: ignore[index]
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_role(self, inter: discord.Interaction) -> None:
        if inter.guild:
            await update_guild_module_config(inter.guild.id, recruitment_approved_role_id=int(inter.data["values"][0]))  # type: ignore[index]
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Texto/Cor", style=discord.ButtonStyle.primary, emoji="🎨", row=4)
    async def edit_panel(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            await inter.response.send_modal(RecruitmentPanelModal(self, inter.guild.id))

    @discord.ui.button(label="Roblox", style=discord.ButtonStyle.secondary, emoji="🎮", row=4)
    async def toggle_roblox(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            cfg = await get_guild_module_config(inter.guild.id)
            await update_guild_module_config(inter.guild.id, recruitment_roblox_enabled=not cfg.recruitment_roblox_enabled)
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Perguntas", style=discord.ButtonStyle.primary, emoji="❓", row=4)
    async def manage_questions(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            view = QuestionsManagerView(self, owner_id=self.owner_id)
            await inter.response.edit_message(embed=await view.build_embed(inter.guild), view=view)

    @discord.ui.button(label="Enviar Painel", style=discord.ButtonStyle.success, emoji="📨", row=4)
    async def send_panel(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        rt = get_recruitment_runtime(inter.guild.id)
        panel_ch_id = parse_id(rt.get("panel_channel_id"))
        missing = [
            lbl
            for ok, lbl in (
                (panel_ch_id, "Canal do Painel"),
                (cfg.recruitment_answers_channel_id, "Canal de Respostas"),
                (cfg.recruitment_results_channel_id, "Canal de Resultados"),
                (cfg.recruitment_form_category_id, "Categoria dos Formulários"),
                (cfg.recruitment_team_role_id, "Cargo dos Avaliadores"),
                (cfg.recruitment_approved_role_id, "Cargo do Aprovado"),
            )
            if not ok
        ]
        if missing:
            return await inter.response.send_message("⚠️ Configure antes: **" + ", ".join(missing) + "**.", ephemeral=True)
        ch = inter.guild.get_channel(int(panel_ch_id))  # type: ignore[arg-type]
        if not isinstance(ch, discord.TextChannel):
            return await inter.response.send_message("❌ Canal do Painel inválido.", ephemeral=True)
        await ch.send(view=PainelEquipeLayout.for_guild(inter.guild))
        await inter.response.send_message(f"✅ Painel de Recrutamento de Equipe enviado em {ch.mention}!", ephemeral=True)
