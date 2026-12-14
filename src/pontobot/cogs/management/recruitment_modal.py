"""Modal e seletor auxiliar de Recrutamento de Equipe no /management."""

from __future__ import annotations

import contextlib

import discord

from pontobot.cogs.recruitment.helpers import (
    DEFAULT_PANEL_COLOR,
    get_panel_color,
    get_recruitment_runtime,
    load_questions,
    parse_color_input,
    reset_questions_to_default,
    save_questions,
    save_recruitment_runtime,
)
from pontobot.cogs.recruitment.views import DEFAULT_PANEL_TEXT
from pontobot.utils.modules import get_guild_module_config, update_guild_module_config


class RecruitmentPanelModal(discord.ui.Modal, title="Editar Painel de Recrutamento"):
    color_input = discord.ui.TextInput(
        label="Cor do Painel (HEX)",
        placeholder="Ex: #F1C40F ou F1C40F",
        required=True,
        max_length=12,
    )
    text_input = discord.ui.TextInput(
        label="Texto Central do Painel",
        placeholder="Digite o texto central exibido no painel...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1500,
    )

    def __init__(self, parent_view, guild_id: int) -> None:
        super().__init__()
        self.parent_view = parent_view
        runtime = get_recruitment_runtime(guild_id)
        color = runtime.get("panel_color")
        accent = color if isinstance(color, int) and 0 <= color <= 0xFFFFFF else DEFAULT_PANEL_COLOR
        text = runtime.get("panel_text")
        self.color_input.default = f"#{accent:06X}"
        self.text_input.default = text if isinstance(text, str) and text.strip() else DEFAULT_PANEL_TEXT

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        parsed_color = parse_color_input(self.color_input.value)
        if parsed_color is None:
            return await interaction.response.send_message(
                "⚠️ Cor inválida. Use um valor hexadecimal como `#F1C40F` ou `F1C40F`.",
                ephemeral=True,
            )
        text_val = self.text_input.value.strip()
        save_recruitment_runtime(interaction.guild.id, panel_color=parsed_color, panel_text=text_val)
        await interaction.response.edit_message(
            embed=await self.parent_view.build_embed(interaction.guild),
            view=self.parent_view,
        )


class EvaluatorsRoleView(discord.ui.View):
    """Seletor rápido para o Cargo dos Avaliadores."""

    def __init__(self, parent_view, panel_interaction: discord.Interaction) -> None:
        super().__init__(timeout=120)
        self.parent_view = parent_view
        self.panel_interaction = panel_interaction
        sel = discord.ui.RoleSelect(placeholder="Selecione o Cargo dos Avaliadores...", min_values=1, max_values=1)
        sel.callback = self._on_role
        self.add_item(sel)

    async def _on_role(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        role_id = int(inter.data["values"][0])  # type: ignore[index]
        await update_guild_module_config(inter.guild.id, recruitment_team_role_id=role_id)
        await inter.response.edit_message(content=f"✅ Cargo dos Avaliadores definido para <@&{role_id}>!", view=None)
        with contextlib.suppress(discord.HTTPException):
            await self.panel_interaction.edit_original_response(
                embed=await self.parent_view.build_embed(inter.guild),
                view=self.parent_view,
            )


class QuestionsEditModal(discord.ui.Modal, title="Editar Perguntas (1 por linha)"):
    questions_input = discord.ui.TextInput(
        label="Perguntas do Formulário (uma por linha)",
        placeholder="Digite uma pergunta por linha...",
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=4000,
    )

    def __init__(self, manager_view: QuestionsManagerView) -> None:
        super().__init__()
        self.manager_view = manager_view
        self.questions_input.default = "\n".join(load_questions())[:4000]

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        lines = [line.strip() for line in self.questions_input.value.splitlines() if line.strip()]
        if not lines:
            return await interaction.response.send_message("⚠️ Informe pelo menos uma pergunta.", ephemeral=True)
        save_questions(lines)
        await interaction.response.edit_message(
            embed=await self.manager_view.build_embed(interaction.guild),
            view=self.manager_view,
        )


class QuestionsManagerView(discord.ui.View):
    """Permite visualizar, editar/resetar perguntas e escolher o cargo de avaliador."""

    def __init__(self, parent_view, owner_id: int) -> None:
        super().__init__(timeout=300)
        self.parent_view = parent_view
        self.owner_id = owner_id
        role_sel = discord.ui.RoleSelect(
            placeholder="Selecione o Cargo dos Avaliadores...",
            min_values=1,
            max_values=1,
            row=0,
        )
        role_sel.callback = self._on_evaluator_role
        self.add_item(role_sel)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("❌ Apenas quem abriu o painel pode editar.", ephemeral=True)
            return False
        return True

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = await get_guild_module_config(guild.id)
        role_str = f"<@&{cfg.recruitment_team_role_id}>" if cfg.recruitment_team_role_id else "`Não definido`"
        qs = load_questions()
        lines = [f"**{i}.** {q}" for i, q in enumerate(qs, start=1)]
        text = "\n".join(lines) if lines else "`Nenhuma pergunta configurada.`"
        if len(text) > 3800:
            text = text[:3796] + "\n..."
        embed = discord.Embed(
            title=f"❓ Perguntas do Formulário ({len(qs)}) | {guild.name}",
            description=text,
            color=get_panel_color(guild.id),
        )
        embed.add_field(name="👀 Cargo dos Avaliadores", value=role_str, inline=False)
        return embed

    async def _on_evaluator_role(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        role_id = int(inter.data["values"][0])  # type: ignore[index]
        await update_guild_module_config(inter.guild.id, recruitment_team_role_id=role_id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Editar Perguntas", style=discord.ButtonStyle.primary, emoji="✏️", row=1)
    async def edit_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        await inter.response.send_modal(QuestionsEditModal(self))

    @discord.ui.button(label="Resetar Padrão", style=discord.ButtonStyle.danger, emoji="🔄", row=1)
    async def reset_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        reset_questions_to_default()
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)
        await inter.followup.send("🔄 Perguntas restauradas para o padrão original!", ephemeral=True)

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary, emoji="⬅️", row=1)
    async def back_btn(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if inter.guild:
            await inter.response.edit_message(
                embed=await self.parent_view.build_embed(inter.guild),
                view=self.parent_view,
            )
            self.stop()
