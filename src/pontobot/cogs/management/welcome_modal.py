"""Modal para editar a cor e a imagem (banner) do embed de boas-vindas."""

from __future__ import annotations

import discord

from pontobot.utils.modules import update_guild_module_config

DEFAULT_WELCOME_COLOR = 0x09FF00
DEFAULT_LEAVE_COLOR = 0xE74C3C


def parse_color_input(raw: str | None) -> int | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.startswith("#"):
        cleaned = cleaned[1:]
    elif cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    try:
        value = int(cleaned, 16)
    except ValueError:
        return None
    return value if 0 <= value <= 0xFFFFFF else None


class WelcomeVisualModal(discord.ui.Modal, title="Editar Visual de Boas-vindas"):
    color_input = discord.ui.TextInput(
        label="Cor do Embed (HEX)",
        placeholder="Ex: #09FF00 ou 09FF00",
        required=True,
        max_length=12,
    )
    image_input = discord.ui.TextInput(
        label="URL da Imagem (deixe vazio para remover)",
        placeholder="https://... (ou vazio)",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=500,
    )

    def __init__(self, parent_view, current_color: int, current_image: str) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.color_input.default = f"#{current_color:06X}"
        self.image_input.default = current_image

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        parsed_color = parse_color_input(self.color_input.value)
        if parsed_color is None:
            return await interaction.response.send_message(
                "⚠️ Cor inválida. Use um valor hexadecimal como `#09FF00` ou `09FF00`.",
                ephemeral=True,
            )

        image_url = (self.image_input.value or "").strip()
        if image_url and not (image_url.startswith("https://") or image_url.startswith("http://")):
            return await interaction.response.send_message(
                "⚠️ A URL da imagem deve começar com `https://` ou `http://` (ou ficar vazia).",
                ephemeral=True,
            )

        await update_guild_module_config(
            interaction.guild.id,
            welcome_embed_color=parsed_color,
            welcome_banner_url=image_url,
        )
        await interaction.response.edit_message(
            embed=await self.parent_view.build_embed(interaction.guild),
            view=self.parent_view,
        )


class LeaveVisualModal(discord.ui.Modal, title="Editar Visual de Saídas"):
    color_input = discord.ui.TextInput(
        label="Cor do Embed (HEX)",
        placeholder="Ex: #E74C3C ou E74C3C",
        required=True,
        max_length=12,
    )
    image_input = discord.ui.TextInput(
        label="URL da Imagem (deixe vazio para remover)",
        placeholder="https://... (ou vazio)",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=500,
    )

    def __init__(self, parent_view, current_color: int, current_image: str) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.color_input.default = f"#{current_color:06X}"
        self.image_input.default = current_image

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        parsed_color = parse_color_input(self.color_input.value)
        if parsed_color is None:
            return await interaction.response.send_message(
                "⚠️ Cor inválida. Use um valor hexadecimal como `#E74C3C` ou `E74C3C`.",
                ephemeral=True,
            )

        image_url = (self.image_input.value or "").strip()
        if image_url and not (image_url.startswith("https://") or image_url.startswith("http://")):
            return await interaction.response.send_message(
                "⚠️ A URL da imagem deve começar com `https://` ou `http://` (ou ficar vazia).",
                ephemeral=True,
            )

        await update_guild_module_config(
            interaction.guild.id,
            leave_embed_color=parsed_color,
            leave_banner_url=image_url,
        )
        await interaction.response.edit_message(
            embed=await self.parent_view.build_embed(interaction.guild),
            view=self.parent_view,
        )
