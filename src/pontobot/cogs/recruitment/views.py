"""Views do módulo de Recrutamento de Equipe."""

from __future__ import annotations

import asyncio
import logging
import re

import discord

from pontobot.utils.modules import get_guild_module_config, require_module_enabled

from .decision_view import DecisaoCandidaturaView
from .helpers import (
    DEFAULT_PANEL_COLOR,
    DEFAULT_PANEL_TEXT,
    formularios_ativos,
    get_candidate_status_lists,
    get_recruitment_runtime,
    is_recruitment_form_open,
)

__all__ = ["BotaoCandidatarEquipe", "DecisaoCandidaturaView", "PainelEquipeLayout"]

logger = logging.getLogger(__name__)


class BotaoCandidatarEquipe(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Quero ser recrutado!",
            emoji="📋",
            style=discord.ButtonStyle.danger,
            custom_id="candidatura_equipe_btn",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "recruitment"):
            return
        if not is_recruitment_form_open(interaction.guild.id):
            return await interaction.response.send_message(
                "🔒 O recrutamento para a Equipe está **encerrado** no momento.", ephemeral=True
            )
        config = await get_guild_module_config(interaction.guild.id)
        approved_role_id = config.recruitment_approved_role_id
        if approved_role_id and any(r.id == approved_role_id for r in interaction.user.roles):
            return await interaction.response.send_message("Você já foi recrutado", ephemeral=True)

        pending_ids, rejected_ids = get_candidate_status_lists(interaction.guild.id)
        slug = re.sub(r"[^a-z0-9]", "", interaction.user.name.lower()) or str(interaction.user.id)
        nome_canal = f"form-{slug}"[:95]
        existente = discord.utils.get(interaction.guild.text_channels, name=nome_canal)

        if interaction.user.id in formularios_ativos or interaction.user.id in pending_ids or existente is not None:
            return await interaction.response.send_message("Sua candidatura está em análise", ephemeral=True)

        if interaction.user.id in rejected_ids:
            return await interaction.response.send_message(
                "Você foi reprovado nesta seleção. Aguarde o formulário ser resetado",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True)
        cat = (
            interaction.guild.get_channel(config.recruitment_form_category_id)
            if config.recruitment_form_category_id
            else None
        )
        if not isinstance(cat, discord.CategoryChannel):
            cat = None
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True
            ),
            interaction.guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, manage_channels=True, read_message_history=True
            ),
        }
        try:
            canal = await interaction.guild.create_text_channel(
                name=nome_canal,
                category=cat,
                topic=f"Formulário de recrutamento | {interaction.user.id}",
                overwrites=overwrites,
                reason=f"Formulário de Equipe por {interaction.user}",
            )
        except discord.Forbidden:
            return await interaction.followup.send("❌ Sem permissão para criar canais.", ephemeral=True)

        formularios_ativos.add(interaction.user.id)
        await interaction.followup.send(f"✅ Formulário criado! Acesse {canal.mention}.", ephemeral=True)
        cog = interaction.client.get_cog("Recruitment")  # type: ignore[attr-defined]
        if cog and hasattr(cog, "start_interview"):
            task = asyncio.create_task(cog.start_interview(canal, interaction.user))
            task.add_done_callback(
                lambda t: (
                    logger.error("Erro na entrevista de recrutamento: %s", t.exception())
                    if not t.cancelled() and t.exception()
                    else None
                )
            )


class PainelEquipeLayout(discord.ui.LayoutView):
    def __init__(
        self,
        guild_name: str = "Nossa Comunidade",
        custom_text: str | None = None,
        accent_color: int = DEFAULT_PANEL_COLOR,
    ) -> None:
        super().__init__(timeout=None)
        body = (custom_text or DEFAULT_PANEL_TEXT).strip()
        texto = f"# Candidatura para Equipe — {guild_name}\n\n{body}\n\n-# {guild_name} • Processo Seletivo da Equipe"
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(texto),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.ActionRow(BotaoCandidatarEquipe()),
                accent_color=accent_color,
            )
        )

    @classmethod
    def for_guild(cls, guild: discord.Guild) -> PainelEquipeLayout:
        runtime = get_recruitment_runtime(guild.id)
        text = runtime.get("panel_text")
        color = runtime.get("panel_color")
        accent = color if isinstance(color, int) and 0 <= color <= 0xFFFFFF else DEFAULT_PANEL_COLOR
        return cls(guild.name, custom_text=text if isinstance(text, str) else None, accent_color=accent)
