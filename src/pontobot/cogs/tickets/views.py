"""Views e Modals do Sistema de Tickets."""

from __future__ import annotations

import asyncio
import contextlib
import io
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from pontobot.database.models import Ticket
from pontobot.utils.modules import get_guild_module_config, require_module_enabled

from .helpers import (
    DEFAULT_PANEL_DESC,
    DEFAULT_PANEL_TITLE,
    FEEDBACK_COLOR,
    PANEL_COLOR,
    build_ticket_open_embed,
    find_staff,
    get_runtime_settings,
    is_staff,
    next_ticket_number,
    parse_id,
    parse_topic,
    record_ticket_rating,
    sync_ranking_channel,
    ticket_overwrites,
)
from .modals import AddMemberModal
from .options import build_ticket_select_options, get_ticket_options, get_ticket_panel_config

_CLOSING_CHANNELS: set[int] = set()


class TicketRatingView(discord.ui.View):
    def __init__(self, bot: discord.Client, guild_id: int, staff_id: int | None, ticket_number: int) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.guild_id = guild_id
        self.staff_id = staff_id
        self.ticket_number = ticket_number
        for stars in range(1, 6):
            btn = discord.ui.Button(label=f"{stars} ⭐", style=discord.ButtonStyle.secondary)
            btn.callback = self._make_cb(stars)
            self.add_item(btn)

    def _make_cb(self, stars: int):
        async def callback(interaction: discord.Interaction) -> None:
            await record_ticket_rating(self.guild_id, self.staff_id, stars)
            rec = await Ticket.filter(guild_id=self.guild_id, ticket_number=self.ticket_number).order_by("-id").first()
            if rec:
                rec.rating = stars
                await rec.save(update_fields=["rating"])
            await sync_ranking_channel(self.bot, self.guild_id)
            for item in self.children:
                if isinstance(item, discord.ui.Button):
                    item.disabled = True
            await interaction.response.edit_message(content=f"✅ Obrigado! Avaliação registrada: **{stars} ⭐**.", view=self)
            self.stop()

        return callback


class TicketPanel(discord.ui.LayoutView):
    def __init__(
        self,
        guild_id: int | None = None,
        *,
        title: str = f"🎫 {DEFAULT_PANEL_TITLE}",
        description: str = DEFAULT_PANEL_DESC,
        footer_text: str = "Sistema de Ticket",
        accent_color: int = PANEL_COLOR,
        image_url: str | None = None,
    ) -> None:
        super().__init__(timeout=None)
        select = discord.ui.Select(
            placeholder="Selecione uma opção",
            options=build_ticket_select_options(guild_id),
            custom_id="tickets:categoria",
        )
        select.callback = self.on_select

        items: list[discord.ui.Item] = [discord.ui.TextDisplay(f"# {title}\n\n{description}")]
        if image_url and image_url.strip():
            items.append(discord.ui.MediaGallery(discord.MediaGalleryItem(image_url.strip())))
        items += [
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.ActionRow(select),
            discord.ui.TextDisplay(f"-# {footer_text}"),
        ]
        self.add_item(discord.ui.Container(*items, accent_color=accent_color))

    @classmethod
    async def build_for_guild(
        cls, bot: discord.Client, guild_id: int, image_url: str | None = None, color: int | None = None
    ) -> TicketPanel:
        cfg = await get_ticket_panel_config(bot, guild_id, image_url=image_url, color=color)
        img = cfg["image_url"] if isinstance(cfg["image_url"], str) else None
        return cls(
            guild_id,
            title=str(cfg["title"]),
            description=str(cfg["description"]),
            footer_text=str(cfg["footer_text"]),
            accent_color=int(cfg["accent_color"]),  # type: ignore[arg-type]
            image_url=img,
        )

    async def _reset(self, interaction: discord.Interaction) -> None:
        if interaction.message:
            view = await TicketPanel.build_for_guild(interaction.client, interaction.guild.id) if interaction.guild else TicketPanel()
            with contextlib.suppress(discord.HTTPException):
                await interaction.message.edit(view=view)

    async def on_select(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if not guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "tickets"):
            return await self._reset(interaction)

        val = interaction.data["values"][0]  # type: ignore[index]
        opt = next((o for o in get_ticket_options(guild.id) if o["value"] == val), None)
        cat_label = opt["label"] if opt else val.title()
        cat_emoji = opt["emoji"] if opt and opt.get("emoji") else "🎫"

        config = await get_guild_module_config(guild.id)
        runtime = get_runtime_settings(guild.id)
        cat_id = parse_id(runtime.get("ticket_categories", {}).get(val)) or config.ticket_category_id
        category = guild.get_channel(cat_id) if cat_id else None
        if not isinstance(category, discord.CategoryChannel):
            await self._reset(interaction)
            return await interaction.response.send_message(
                f"A categoria do ticket **{cat_label}** ainda não foi configurada em `/management`.",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        num = next_ticket_number(category)
        support_role = guild.get_role(config.ticket_support_role_id) if config.ticket_support_role_id else None
        ch = await guild.create_text_channel(
            name=f"ticket-{num:04d}",
            category=category,
            topic=f"Ticket #{num} | Aberto por {interaction.user} ({interaction.user.id})",
            overwrites=ticket_overwrites(guild, interaction.user, support_role),
        )
        await Ticket.create(
            guild_id=guild.id,
            ticket_number=num,
            channel_id=ch.id,
            opener_id=interaction.user.id,
            category=val,
        )
        embed = build_ticket_open_embed(interaction.user, num, cat_label, cat_emoji, discord.utils.utcnow())
        mention = support_role.mention if support_role else ""
        await ch.send(content=f"{interaction.user.mention} {mention}".strip(), embed=embed, view=TicketControls(interaction.client, num))
        await self._reset(interaction)
        await interaction.followup.send(f"✅ Ticket criado: {ch.mention}", ephemeral=True)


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
        allowed = (opener_id == interaction.user.id) or is_staff(interaction.user, config.ticket_support_role_id, opener_id)
        return allowed, opener_id, config.ticket_support_role_id

    @discord.ui.button(label="Fechar ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="ticket:close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await require_module_enabled(interaction, "tickets"):
            return
        allowed, opener_id, support_role_id = await self._context(interaction)
        if not allowed or not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Somente quem abriu ou a equipe pode fechar.", ephemeral=True)
        channel = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None
        if channel and channel.id in _CLOSING_CHANNELS:
            return await interaction.response.send_message("Este ticket já está sendo fechado.", ephemeral=True)
        if channel:
            _CLOSING_CHANNELS.add(channel.id)
        try:
            staff = await find_staff(channel, support_role_id, opener_id, interaction.user) if channel else None
            num_match = re.search(r"\d+", channel.name) if channel else None
            ticket_num = int(num_match.group()) if num_match else (self.ticket_number or 0)
            await interaction.response.send_message("O ticket será arquivado e fechado em 5 segundos...", ephemeral=True)

            lines = [f"=== HISTÓRICO DO TICKET #{ticket_num} ===", f"Servidor: {interaction.guild.name}", "=" * 40]
            if channel:
                async for msg in channel.history(limit=300, oldest_first=True):
                    ts = msg.created_at.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M")
                    lines.append(f"[{ts}] {msg.author}: {msg.clean_content or '[Anexo]'}")
            transcript = "\n".join(lines).encode("utf-8")

            if channel:
                rec = await Ticket.filter(channel_id=channel.id).first()
                if rec:
                    rec.status = "closed"
                    rec.closed_at = datetime.now(ZoneInfo("UTC"))
                    if staff:
                        rec.staff_id = staff.id
                    await rec.save()

            config = await get_guild_module_config(interaction.guild.id)
            log_ch = interaction.guild.get_channel(config.ticket_log_channel_id) if config.ticket_log_channel_id else None
            if isinstance(log_ch, discord.TextChannel):
                emb = discord.Embed(
                    title=f"📁 Ticket #{ticket_num} Encerrado",
                    description=f"• **Aberto por:** <@{opener_id}>\n• **Fechado por:** {interaction.user.mention}\n• **Atendido por:** {staff.mention if staff else 'N/A'}",
                    color=PANEL_COLOR,
                )
                await log_ch.send(embed=emb, file=discord.File(io.BytesIO(transcript), filename=f"ticket-{ticket_num}.txt"))

            if opener_id and (opener := interaction.guild.get_member(opener_id)):
                try:
                    view = TicketRatingView(interaction.client, interaction.guild.id, staff.id if staff else None, ticket_num)
                    await opener.send(
                        embed=discord.Embed(title="⭐ Avaliação de Atendimento", description=f"Avalie seu ticket #{ticket_num} em **{interaction.guild.name}**:", color=FEEDBACK_COLOR),
                        view=view,
                        file=discord.File(io.BytesIO(transcript), filename=f"seu-ticket-{ticket_num}.txt"),
                    )
                except discord.HTTPException:
                    pass

            await asyncio.sleep(5)
            if channel:
                await channel.delete(reason=f"Ticket fechado por {interaction.user}")
        finally:
            if channel:
                _CLOSING_CHANNELS.discard(channel.id)

    @discord.ui.button(label="Adicionar membro", style=discord.ButtonStyle.secondary, emoji="\u2795", custom_id="ticket:add_member")
    async def add_member(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await require_module_enabled(interaction, "tickets"):
            return
        allowed, _, _ = await self._context(interaction)
        if not allowed or not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message("Sem permissão para adicionar membros.", ephemeral=True)
        await interaction.response.send_modal(AddMemberModal(interaction.channel))
