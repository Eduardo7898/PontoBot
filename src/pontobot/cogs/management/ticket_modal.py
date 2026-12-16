"""Modais e gerenciador de botões/textos do Sistema de Tickets no /management."""

from __future__ import annotations

import discord

from pontobot.cogs.tickets.helpers import save_runtime_settings
from pontobot.cogs.tickets.options import (
    get_panel_description,
    get_ticket_options,
    save_ticket_options,
    slugify_ticket_value,
)
from pontobot.utils.views import OwnedView

from .ticket_category_modal import TicketCategoryMessageModal


class TicketPanelTextModal(discord.ui.Modal, title="Editar Texto Central do Painel"):
    text_input = discord.ui.TextInput(
        label="Texto Central do Painel de Tickets",
        placeholder="Digite o texto central exibido no painel de tickets...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=2000,
    )

    def __init__(self, parent_view, guild_id: int) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.text_input.default = get_panel_description(guild_id)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        save_runtime_settings(interaction.guild.id, panel_desc=self.text_input.value.strip())
        await interaction.response.edit_message(
            embed=await self.parent_view.build_embed(interaction.guild),
            view=self.parent_view,
        )


class TicketOptionModal(discord.ui.Modal):
    label_input = discord.ui.TextInput(
        label="Nome do Botão",
        placeholder="Ex: Suporte Técnico",
        required=True,
        max_length=80,
    )
    emoji_input = discord.ui.TextInput(
        label="Emoji (opcional)",
        placeholder="Ex: 🛠️",
        required=False,
        max_length=16,
    )
    desc_input = discord.ui.TextInput(
        label="Descrição do Botão (opcional)",
        placeholder="Ex: Problemas técnicos e bugs no servidor",
        required=False,
        max_length=100,
    )

    def __init__(
        self,
        manager_view: TicketOptionsManagerView,
        guild_id: int,
        mode: str = "add",
        existing: dict[str, str] | None = None,
    ) -> None:
        super().__init__(title="Adicionar Botão de Ticket" if mode == "add" else "Editar / Renomear Botão")
        self.manager_view = manager_view
        self.guild_id = guild_id
        self.mode = mode
        self.existing_value = existing["value"] if existing else None
        if existing:
            self.label_input.default = existing.get("label", "")
            self.emoji_input.default = existing.get("emoji", "")
            self.desc_input.default = existing.get("description", "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        label = self.label_input.value.strip()
        emoji = self.emoji_input.value.strip()
        desc = self.desc_input.value.strip()
        if not label:
            return await interaction.response.send_message("❌ O nome do botão não pode ficar vazio.", ephemeral=True)

        options = get_ticket_options(interaction.guild.id)
        if self.mode == "add":
            if len(options) >= 25:
                return await interaction.response.send_message(
                    "❌ Limite máximo de 25 botões atingido.", ephemeral=True
                )
            val = slugify_ticket_value(label, {o["value"] for o in options})
            options.append({"value": val, "label": label, "emoji": emoji, "description": desc})
            target_val = val
        else:
            target_val = self.existing_value or ""
            for opt in options:
                if opt["value"] == target_val:
                    opt["label"] = label
                    opt["emoji"] = emoji
                    opt["description"] = desc
                    break

        save_ticket_options(interaction.guild.id, options)
        refreshed = TicketOptionsManagerView(
            self.manager_view.parent_view,
            owner_id=self.manager_view.owner_id,
            guild_id=interaction.guild.id,
            selected_value=target_val,
        )
        await interaction.response.edit_message(
            embed=await refreshed.build_embed(interaction.guild),
            view=refreshed,
        )


class TicketOptionsManagerView(OwnedView):
    """Gerencia adicionar, renomear/editar e remover botões do painel de tickets."""

    def __init__(
        self,
        parent_view,
        owner_id: int,
        guild_id: int,
        selected_value: str | None = None,
    ) -> None:
        super().__init__(owner_id=owner_id)
        self.parent_view = parent_view
        options = get_ticket_options(guild_id)
        values = [o["value"] for o in options]
        self.selected_value: str | None = (
            selected_value if selected_value in values else (values[0] if values else None)
        )

        if options:
            select = discord.ui.Select(
                placeholder="Selecione um botão para editar ou remover...",
                options=[
                    discord.SelectOption(
                        label=o["label"][:100],
                        value=o["value"][:100],
                        emoji=o.get("emoji") or None,
                        description=(o.get("description") or "")[:100] or None,
                        default=(o["value"] == self.selected_value),
                    )
                    for o in options[:25]
                ],
                row=0,
            )
            select.callback = self._on_select
            self.add_item(select)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        options = get_ticket_options(guild.id)
        lines = []
        for idx, opt in enumerate(options, start=1):
            emoji = f"{opt['emoji']} " if opt.get("emoji") else ""
            desc = f"\n↳ *{opt['description']}*" if opt.get("description") else ""
            msg_status = "Personalizada" if opt.get("ticket_message") else "Padrão"
            lines.append(f"**{idx}.** {emoji}**{opt['label']}** (`{opt['value']}`) • 💬 `{msg_status}`{desc}")
        embed = discord.Embed(
            title=f"🔘 Botões do Painel de Tickets | {guild.name}",
            description="\n".join(lines) if lines else "*Nenhum botão configurado.*",
            color=discord.Color.gold(),
        )
        embed.set_footer(text="Selecione um botão abaixo para editar/renomear ou remover.")
        return embed

    async def _on_select(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        self.selected_value = inter.data["values"][0]  # type: ignore[index]
        refreshed = TicketOptionsManagerView(
            self.parent_view,
            owner_id=self.owner_id,
            guild_id=inter.guild.id,
            selected_value=self.selected_value,
        )
        await inter.response.edit_message(embed=await refreshed.build_embed(inter.guild), view=refreshed)

    @discord.ui.button(label="Adicionar", style=discord.ButtonStyle.success, emoji="🆕", row=1)
    async def add_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            await inter.response.send_modal(TicketOptionModal(self, inter.guild.id, mode="add"))

    @discord.ui.button(label="Renomear / Editar", style=discord.ButtonStyle.primary, emoji="✏️", row=1)
    async def edit_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild or not self.selected_value:
            return await inter.response.send_message("⚠️ Selecione um botão primeiro.", ephemeral=True)
        options = get_ticket_options(inter.guild.id)
        current = next((o for o in options if o["value"] == self.selected_value), None)
        if not current:
            return await inter.response.send_message("❌ Botão não encontrado.", ephemeral=True)
        await inter.response.send_modal(TicketOptionModal(self, inter.guild.id, mode="edit", existing=current))

    @discord.ui.button(label="Remover", style=discord.ButtonStyle.danger, emoji="🗑️", row=1)
    async def remove_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild or not self.selected_value:
            return await inter.response.send_message("⚠️ Selecione um botão primeiro.", ephemeral=True)
        options = get_ticket_options(inter.guild.id)
        if len(options) <= 1:
            return await inter.response.send_message("⚠️ O painel precisa ter pelo menos 1 botão.", ephemeral=True)
        filtered = [o for o in options if o["value"] != self.selected_value]
        save_ticket_options(inter.guild.id, filtered)
        refreshed = TicketOptionsManagerView(
            self.parent_view,
            owner_id=self.owner_id,
            guild_id=inter.guild.id,
        )
        await inter.response.edit_message(embed=await refreshed.build_embed(inter.guild), view=refreshed)

    @discord.ui.button(label="Personalizar mensagem", style=discord.ButtonStyle.secondary, emoji="💬", row=2)
    async def edit_message_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild or not self.selected_value:
            return await inter.response.send_message("⚠️ Selecione um botão primeiro.", ephemeral=True)
        options = get_ticket_options(inter.guild.id)
        current = next((o for o in options if o["value"] == self.selected_value), None)
        if not current:
            return await inter.response.send_message("❌ Botão não encontrado.", ephemeral=True)
        await inter.response.send_modal(TicketCategoryMessageModal(self, existing=current))

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, emoji="⬅️", row=1)
    async def back_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        from .extra_views import TicketsConfigView

        new_view = TicketsConfigView(
            self.parent_view.cog,
            owner_id=self.owner_id,
            lang=self.parent_view.lang,
            guild_id=inter.guild.id,
        )
        await inter.response.edit_message(embed=await new_view.build_embed(inter.guild), view=new_view)
        self.stop()
