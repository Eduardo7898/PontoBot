"""View de avaliação de atendimento de Tickets."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from pontobot.database.models import Ticket

from .helpers import record_ticket_rating, sync_ranking_channel
from .options import get_ticket_panel_color


class TicketRatingView(discord.ui.LayoutView):
    def __init__(
        self,
        bot: discord.Client,
        guild_id: int,
        staff_id: int | None,
        ticket_number: int,
        guild_name: str = "Servidor",
        *,
        ticket_id: int | None = None,
        sent_at: datetime | None = None,
    ) -> None:
        super().__init__(timeout=None)
        self.bot, self.guild_id, self.staff_id, self.ticket_number = bot, guild_id, staff_id, ticket_number
        self.ticket_id = ticket_id
        now = sent_at or datetime.now(ZoneInfo("America/Sao_Paulo"))
        self.footer_text = f"Sistema de avaliação • {guild_name} • {now.strftime('%d/%m/%Y %H:%M')}"
        self._render(
            f"## ⭐ Avaliação de Atendimento\nAvalie seu ticket #{ticket_number} em **{guild_name}**:", disabled=False
        )

    def _render(self, text: str, *, disabled: bool) -> None:
        self.clear_items()
        buttons = [
            discord.ui.Button(label=f"{s} ⭐", style=discord.ButtonStyle.secondary, disabled=disabled)
            for s in range(1, 6)
        ]
        for s, btn in enumerate(buttons, start=1):
            btn.callback = self._make_cb(s)
        sep = discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
        color = get_ticket_panel_color(self.guild_id)
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(text),
                sep,
                discord.ui.ActionRow(*buttons),
                discord.ui.TextDisplay(f"-# {self.footer_text}"),
                accent_color=color,
            )
        )

    def _make_cb(self, stars: int):
        async def callback(interaction: discord.Interaction) -> None:
            await record_ticket_rating(self.guild_id, self.staff_id, stars)
            rec = (
                await Ticket.get_or_none(id=self.ticket_id)
                if self.ticket_id
                else await Ticket.filter(guild_id=self.guild_id, ticket_number=self.ticket_number)
                .order_by("-id")
                .first()
            )
            if rec:
                rec.rating = stars
                await rec.save(update_fields=["rating"])
            await sync_ranking_channel(self.bot, self.guild_id)
            self._render(
                f"## ⭐ Avaliação de Atendimento\n✅ Obrigado! Avaliação registrada: **{stars} ⭐**.", disabled=True
            )
            await interaction.response.edit_message(view=self)
            self.stop()

        return callback
