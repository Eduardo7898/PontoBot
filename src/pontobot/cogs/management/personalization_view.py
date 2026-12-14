"""Sub-view e modais de Personalização (Cor do Sistema, Status e Transmitindo)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.utils.bot_personalization import (
    ACTIVITY_LABELS,
    STATUS_LABELS,
    get_presence_settings,
    get_system_color,
    reset_presence_settings,
    save_presence_settings,
    save_system_color,
)

from .module_views import _BaseModuleSubView

if TYPE_CHECKING:
    from .cog import Management


class SystemColorModal(discord.ui.Modal, title="Cor do Sistema (Painéis Gerais)"):
    color_input = discord.ui.TextInput(
        label="Cor do Sistema (HEX)",
        placeholder="Ex: #5865F2 ou 5865F2",
        required=True,
        max_length=12,
    )

    def __init__(self, parent_view: PersonalizationConfigView) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.color_input.default = f"#{get_system_color():06X}"

    async def on_submit(self, interaction: discord.Interaction) -> None:
        cleaned = str(self.color_input.value).strip().lstrip("#")
        try:
            parsed = int(cleaned, 16) if len(cleaned) == 6 else -1
        except ValueError:
            parsed = -1
        if not (0 <= parsed <= 0xFFFFFF):
            return await interaction.response.send_message("⚠️ Cor inválida. Use um HEX como `#5865F2`.", ephemeral=True)
        save_system_color(parsed)
        if interaction.guild:
            await interaction.response.edit_message(
                embed=await self.parent_view.build_embed(interaction.guild),
                view=self.parent_view,
            )


class BotPresenceModal(discord.ui.Modal, title="Editar Frases de Status / Transmitindo"):
    phrases_input = discord.ui.TextInput(
        label="Frases (1 por linha)",
        placeholder="Use {membros} e {servidor} se quiser...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1500,
    )

    def __init__(self, parent_view: PersonalizationConfigView) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.phrases_input.default = "\n".join(get_presence_settings()["phrases"])

    async def on_submit(self, interaction: discord.Interaction) -> None:
        lines = [ln.strip() for ln in str(self.phrases_input.value).splitlines() if ln.strip()]
        if not lines:
            return await interaction.response.send_message("⚠️ Informe pelo menos uma frase.", ephemeral=True)
        save_presence_settings(phrases=lines)
        if hasattr(self.parent_view.cog.bot, "rotate_presence"):
            await self.parent_view.cog.bot.rotate_presence()
        if interaction.guild:
            await interaction.response.edit_message(
                embed=await self.parent_view.build_embed(interaction.guild),
                view=self.parent_view,
            )


class PersonalizationConfigView(_BaseModuleSubView):
    """Permite personalizar a Cor do Sistema, Status e Atividade (Transmitindo)."""

    def __init__(self, cog: Management, owner_id: int, lang: str) -> None:
        super().__init__(cog, owner_id, lang)
        act_sel = discord.ui.Select(
            placeholder="Selecione o tipo de atividade (Transmitindo, Jogando...)...",
            min_values=1,
            max_values=1,
            options=[discord.SelectOption(label=lbl, value=key) for key, lbl in ACTIVITY_LABELS.items()],
            row=0,
        )
        st_sel = discord.ui.Select(
            placeholder="Selecione o status (Online, Ausente, Não Perturbe, Invisível)...",
            min_values=1,
            max_values=1,
            options=[discord.SelectOption(label=lbl, value=key) for key, lbl in STATUS_LABELS.items()],
            row=1,
        )
        act_sel.callback = self._on_activity_select
        st_sel.callback = self._on_status_select
        self.add_item(act_sel)
        self.add_item(st_sel)
        self._add_back_btn(row=3)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = get_presence_settings()
        sys_color = get_system_color()
        act_label = ACTIVITY_LABELS.get(cfg["activity_type"], cfg["activity_type"])
        st_label = STATUS_LABELS.get(cfg["status_type"], cfg["status_type"])
        phrases_preview = "\n".join(f"`{i}.` {p}" for i, p in enumerate(cfg["phrases"][:6], start=1))
        embed = discord.Embed(
            title=f"🎨 Personalização | {guild.name}",
            description=(
                "Personalize a **Cor do Sistema** (aplicada aos painéis gerais sem cor própria) "
                "e as frases de **Status / Transmitindo** do bot.\n"
                "*(Tickets, Recrutamento e Boas-vindas mantêm suas cores próprias.)*"
            ),
            color=sys_color,
        )
        embed.add_field(name="🎨 Cor do Sistema", value=f"`#{sys_color:06X}`", inline=False)
        embed.add_field(
            name="🤖 Status e Atividade do Bot",
            value=f"**Status:** {st_label}\n**Atividade:** {act_label}\n**Frases:**\n{phrases_preview}",
            inline=False,
        )
        return embed

    async def _on_activity_select(self, inter: discord.Interaction) -> None:
        act = str(inter.data["values"][0])  # type: ignore[index]
        save_presence_settings(activity_type=act)
        if hasattr(self.cog.bot, "rotate_presence"):
            await self.cog.bot.rotate_presence()
        if inter.guild:
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_status_select(self, inter: discord.Interaction) -> None:
        st = str(inter.data["values"][0])  # type: ignore[index]
        save_presence_settings(status_type=st)
        if hasattr(self.cog.bot, "rotate_presence"):
            await self.cog.bot.rotate_presence()
        if inter.guild:
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Cor do Sistema", style=discord.ButtonStyle.primary, emoji="🎨", row=2)
    async def edit_system_color(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        await inter.response.send_modal(SystemColorModal(self))

    @discord.ui.button(label="Editar Frases", style=discord.ButtonStyle.primary, emoji="✏️", row=2)
    async def edit_phrases(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        await inter.response.send_modal(BotPresenceModal(self))

    @discord.ui.button(label="Resetar ao Padrão", style=discord.ButtonStyle.danger, emoji="🔄", row=2)
    async def reset_presence(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        reset_presence_settings()
        if hasattr(self.cog.bot, "rotate_presence"):
            await self.cog.bot.rotate_presence()
        if inter.guild:
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)
