"""Modals do Sistema de Tickets."""

from __future__ import annotations

import re

import discord

from pontobot.cogs.recruitment.helpers import parse_color_input

from .helpers import PANEL_COLOR, get_runtime_settings, save_runtime_settings


class AddMemberModal(discord.ui.Modal, title="Adicionar Membro ao Ticket"):
    member_input = discord.ui.TextInput(label="ID ou Menção do Usuário", placeholder="Ex: 123456789012345678")

    def __init__(self, channel: discord.TextChannel) -> None:
        super().__init__()
        self.channel = channel

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        raw = re.sub(r"\D", "", self.member_input.value)
        if not raw:
            return await interaction.response.send_message("❌ ID inválido.", ephemeral=True)
        member = interaction.guild.get_member(int(raw))
        if not member:
            return await interaction.response.send_message("❌ Membro não encontrado no servidor.", ephemeral=True)
        await self.channel.set_permissions(member, view_channel=True, send_messages=True, read_message_history=True)
        await interaction.response.send_message(f"✅ {member.mention} adicionado ao ticket.", ephemeral=True)


class PublishPanelModal(discord.ui.Modal, title="Configurar e Publicar Painel"):
    color_input = discord.ui.TextInput(
        label="Cor do Painel (HEX)",
        placeholder="Ex: #F1C40F ou F1C40F",
        required=False,
        max_length=12,
    )
    image_input = discord.ui.TextInput(
        label="URL da Imagem/Banner (opcional)",
        placeholder="https://...",
        required=False,
    )

    def __init__(self, cog, guild_id: int) -> None:
        super().__init__()
        self.cog = cog
        self.guild_id = guild_id
        runtime = get_runtime_settings(guild_id)
        saved_color = runtime.get("panel_color")
        accent = saved_color if isinstance(saved_color, int) and 0 <= saved_color <= 0xFFFFFF else PANEL_COLOR
        self.color_input.default = f"#{accent:06X}"
        saved_img = runtime.get("image_url")
        if isinstance(saved_img, str) and saved_img.strip():
            self.image_input.default = saved_img.strip()

    async def on_submit(self, interaction: discord.Interaction) -> None:
        from .views import TicketPanel

        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message("❌ Canal inválido.", ephemeral=True)

        raw_color = self.color_input.value.strip()
        if raw_color:
            parsed_color = parse_color_input(raw_color)
            if parsed_color is None:
                return await interaction.response.send_message(
                    "⚠️ Cor inválida. Use um código hexadecimal como `#F1C40F` ou `F1C40F`.",
                    ephemeral=True,
                )
            color_val = parsed_color
        else:
            color_val = PANEL_COLOR

        img = self.image_input.value.strip() or None
        if img and not img.startswith(("http://", "https://")):
            return await interaction.response.send_message(
                "⚠️ URL da imagem inválida. Use um link começando com `http://` ou `https://`.",
                ephemeral=True,
            )

        save_runtime_settings(self.guild_id, panel_color=color_val, image_url=img)
        panel_view = await TicketPanel.build_for_guild(
            interaction.client,
            self.guild_id,
            image_url=img,
            color=color_val,
        )
        await interaction.channel.send(view=panel_view)
        await interaction.response.send_message("✅ Painel de tickets publicado!", ephemeral=True)
