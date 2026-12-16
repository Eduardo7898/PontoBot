"""Modal para personalizar a mensagem inicial de uma categoria de ticket."""

from __future__ import annotations

import discord

from pontobot.cogs.tickets.options import get_ticket_options, save_ticket_options


class TicketCategoryMessageModal(discord.ui.Modal):
    """Edita a mensagem exibida ao abrir um ticket da categoria selecionada."""

    message_input = discord.ui.TextInput(
        label="Mensagem ao abrir o ticket",
        placeholder="Deixe em branco para usar a mensagem padrão...",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=2000,
    )

    def __init__(self, manager_view, existing: dict[str, str]) -> None:
        title = f"Mensagem: {existing.get('label', 'Categoria')}"[:45]
        super().__init__(title=title)
        self.manager_view = manager_view
        self.category_value = existing["value"]
        self.message_input.default = existing.get("ticket_message", "")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        from .ticket_modal import TicketOptionsManagerView

        options = get_ticket_options(interaction.guild.id)
        for opt in options:
            if opt["value"] == self.category_value:
                opt["ticket_message"] = self.message_input.value.strip()
                break
        save_ticket_options(interaction.guild.id, options)
        refreshed = TicketOptionsManagerView(
            self.manager_view.parent_view,
            owner_id=self.manager_view.owner_id,
            guild_id=interaction.guild.id,
            selected_value=self.category_value,
        )
        await interaction.response.edit_message(
            embed=await refreshed.build_embed(interaction.guild),
            view=refreshed,
        )
