"""Controles internos do canal de ticket (fechar e adicionar membro)."""

from __future__ import annotations

import asyncio
import io
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from pontobot.database.models import Ticket
from pontobot.utils.modules import get_guild_module_config, require_module_enabled

from .helpers import find_staff, get_guild_tz, is_staff, parse_topic
from .modals import AddMemberModal
from .options import get_ticket_panel_color
from .rating_view import TicketRatingView

_CLOSING_CHANNELS: set[int] = set()


class TicketControls(discord.ui.View):
    def __init__(self, bot: discord.Client | None = None, ticket_number: int | None = None) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.ticket_number = ticket_number

    async def _context(self, interaction: discord.Interaction) -> tuple[bool, int | None, int | None]:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return False, None, None
        config = await get_guild_module_config(interaction.guild.id)
        topic = interaction.channel.topic if isinstance(interaction.channel, discord.TextChannel) else None
        opener_id, _ = parse_topic(topic)
        allowed = (opener_id == interaction.user.id) or is_staff(
            interaction.user, config.ticket_support_role_id, opener_id
        )
        return allowed, opener_id, config.ticket_support_role_id

    @discord.ui.button(label="Fechar ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="ticket:close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await require_module_enabled(interaction, "tickets"):
            return
        allowed, opener_id, support_role_id = await self._context(interaction)
        if not allowed or not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(
                "Somente quem abriu ou a equipe pode fechar.", ephemeral=True
            )
        channel = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None
        if channel and channel.id in _CLOSING_CHANNELS:
            return await interaction.response.send_message("Este ticket já está sendo fechado.", ephemeral=True)
        if channel:
            _CLOSING_CHANNELS.add(channel.id)
        try:
            await interaction.response.send_message(
                "O ticket será arquivado e fechado em 5 segundos...", ephemeral=True
            )
            staff = await find_staff(channel, support_role_id, opener_id, interaction.user) if channel else None
            num_match = re.search(r"\d+", channel.name) if channel else None
            ticket_num = int(num_match.group()) if num_match else (self.ticket_number or 0)
            tz = await get_guild_tz(interaction.client, interaction.guild.id)

            lines = [f"=== HISTÓRICO DO TICKET #{ticket_num} ===", f"Servidor: {interaction.guild.name}", "=" * 40]
            if channel:
                async for msg in channel.history(limit=300, oldest_first=True):
                    ts = msg.created_at.astimezone(tz).strftime("%d/%m/%Y %H:%M")
                    lines.append(f"[{ts}] {msg.author}: {msg.clean_content or '[Anexo]'}")
            transcript = "\n".join(lines).encode("utf-8")

            rec = await Ticket.filter(channel_id=channel.id).first() if channel else None
            if rec:
                rec.status = "closed"
                rec.closed_at = datetime.now(ZoneInfo("UTC"))
                if staff:
                    rec.staff_id = staff.id
                await rec.save()

            config = await get_guild_module_config(interaction.guild.id)
            log_ch = (
                interaction.guild.get_channel(config.ticket_log_channel_id) if config.ticket_log_channel_id else None
            )
            if isinstance(log_ch, discord.TextChannel):
                emb = discord.Embed(
                    title=f"📁 Ticket #{ticket_num} Encerrado",
                    description=(
                        f"• **Aberto por:** <@{opener_id}>\n"
                        f"• **Fechado por:** {interaction.user.mention}\n"
                        f"• **Atendido por:** {staff.mention if staff else 'N/A'}"
                    ),
                    color=get_ticket_panel_color(interaction.guild.id),
                )
                await log_ch.send(
                    embed=emb, file=discord.File(io.BytesIO(transcript), filename=f"ticket-{ticket_num}.txt")
                )

            if opener_id and (opener := interaction.guild.get_member(opener_id)):
                try:
                    view = TicketRatingView(
                        interaction.client,
                        interaction.guild.id,
                        staff.id if staff else None,
                        ticket_num,
                        interaction.guild.name,
                        ticket_id=rec.id if rec else None,
                        sent_at=datetime.now(tz),
                    )
                    await opener.send(
                        view=view, file=discord.File(io.BytesIO(transcript), filename=f"seu-ticket-{ticket_num}.txt")
                    )
                except discord.HTTPException:
                    pass

            await asyncio.sleep(5)
            if channel:
                await channel.delete(reason=f"Ticket fechado por {interaction.user}")
        finally:
            if channel:
                _CLOSING_CHANNELS.discard(channel.id)

    @discord.ui.button(
        label="Adicionar membro", style=discord.ButtonStyle.secondary, emoji="\u2795", custom_id="ticket:add_member"
    )
    async def add_member(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await require_module_enabled(interaction, "tickets"):
            return
        allowed, _, _ = await self._context(interaction)
        if not allowed or not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message("Sem permissão para adicionar membros.", ephemeral=True)
        await interaction.response.send_modal(AddMemberModal(interaction.channel))
