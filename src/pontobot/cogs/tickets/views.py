"""Views do painel de abertura do Sistema de Tickets."""

from __future__ import annotations

import contextlib

import discord

from pontobot.database.models import Ticket
from pontobot.utils.modules import get_guild_module_config, require_module_enabled

from .controls_view import TicketControls
from .helpers import (
    DEFAULT_PANEL_DESC,
    DEFAULT_PANEL_TITLE,
    PANEL_COLOR,
    allocate_ticket_number,
    build_ticket_open_embed,
    get_runtime_settings,
    parse_id,
    ticket_overwrites,
)
from .options import build_ticket_select_options, get_ticket_options, get_ticket_panel_color, get_ticket_panel_config

__all__ = ["TicketControls", "TicketPanel"]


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
            view = (
                await TicketPanel.build_for_guild(interaction.client, interaction.guild.id)
                if interaction.guild
                else TicketPanel()
            )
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
        num = await allocate_ticket_number(guild.id, category)
        support_role = guild.get_role(config.ticket_support_role_id) if config.ticket_support_role_id else None
        try:
            ch = await guild.create_text_channel(
                name=f"ticket-{num:04d}",
                category=category,
                topic=f"Ticket #{num} | Aberto por {interaction.user} ({interaction.user.id})",
                overwrites=ticket_overwrites(guild, interaction.user, support_role),
            )
        except discord.Forbidden:
            await self._reset(interaction)
            return await interaction.followup.send("❌ Sem permissão para criar o canal do ticket.", ephemeral=True)
        await Ticket.create(
            guild_id=guild.id,
            ticket_number=num,
            channel_id=ch.id,
            opener_id=interaction.user.id,
            category=val,
        )
        embed = build_ticket_open_embed(
            interaction.user,
            num,
            cat_label,
            cat_emoji,
            discord.utils.utcnow(),
            opt.get("ticket_message") if opt else None,
            get_ticket_panel_color(guild.id),
        )
        mention = support_role.mention if support_role else ""
        await ch.send(
            content=f"{interaction.user.mention} {mention}".strip(),
            embed=embed,
            view=TicketControls(interaction.client, num),
        )
        await self._reset(interaction)
        await interaction.followup.send(f"✅ Ticket criado: {ch.mention}", ephemeral=True)
