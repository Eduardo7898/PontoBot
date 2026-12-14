"""Views do módulo de Recrutamento de Equipe."""

from __future__ import annotations

import contextlib
import re

import discord

from pontobot.utils.modules import get_guild_module_config, require_module_enabled

from .dm_views import get_guild_now, send_approval_dm
from .helpers import (
    DEFAULT_PANEL_COLOR,
    extract_candidate_id,
    formularios_ativos,
    get_candidate_status_lists,
    get_recruitment_runtime,
    is_recruitment_form_open,
    set_candidate_status,
)

DEFAULT_PANEL_TEXT = (
    "Você quer fazer parte da **Equipe**?\n\n"
    "**O que buscamos:**\n"
    "🎯 Maturidade e responsabilidade\n"
    "🛡️ Conhecimento de regras e comandos de administração\n"
    "🎥 Facilidade em registrar provas (prints/vídeos)\n"
    "🤝 Boa comunicação e postura respeitosa\n\n"
    "**Como se candidatar:**\n"
    "Clique no botão abaixo e responda o formulário. Um canal exclusivo será criado para você!"
)


class DecisaoCandidaturaView(discord.ui.View):
    def __init__(self, candidato_id: int | None = None) -> None:
        super().__init__(timeout=None)
        self.candidato_id = candidato_id

    async def _resolve_target(self, interaction: discord.Interaction) -> tuple[discord.Member | None, discord.Role | None]:
        embed = interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None
        cid = self.candidato_id or extract_candidate_id(embed)
        if not interaction.guild or not cid:
            return None, None
        membro = interaction.guild.get_member(cid)
        if membro is None:
            with contextlib.suppress(discord.NotFound):
                membro = await interaction.guild.fetch_member(cid)
        config = await get_guild_module_config(interaction.guild.id)
        cargo = (
            interaction.guild.get_role(config.recruitment_approved_role_id)
            if config.recruitment_approved_role_id
            else None
        )
        return membro, cargo

    async def _post_result(
        self,
        interaction: discord.Interaction,
        aprovado: bool,
        membro: discord.Member | None,
        cargo: discord.Role | None,
    ) -> None:
        if not interaction.guild:
            return
        config = await get_guild_module_config(interaction.guild.id)
        canal = (
            interaction.guild.get_channel(config.recruitment_results_channel_id)
            if config.recruitment_results_channel_id
            else None
        )
        if not isinstance(canal, (discord.TextChannel, discord.Thread)):
            return
        mention = membro.mention if membro else (f"`{self.candidato_id}`" if self.candidato_id else "Candidato")
        now = await get_guild_now(interaction.client, interaction.guild.id)
        if aprovado:
            extra = f"\nCargo atribuído: {cargo.mention}" if cargo else ""
            desc = f"🎉 {mention} foi aprovado(a) na equipe!{extra}\n\nAprovado por {interaction.user.mention}"
            embed = discord.Embed(
                title="Novo membro aprovado!",
                description=desc,
                color=discord.Color.green(),
                timestamp=now,
            )
        else:
            desc = f"😔 Olá {mention}, agradecemos seu interesse, mas você não foi aprovado(a) para a **Equipe** desta vez."
            embed = discord.Embed(
                title="❌ Candidatura Não Aprovada",
                description=desc,
                color=discord.Color.red(),
                timestamp=now,
            )
        embed.set_footer(text=f"Sistema de Formulário • {interaction.guild.name}")
        await canal.send(content=membro.mention if membro else None, embed=embed)

    @discord.ui.button(label="✅ Aprovar", style=discord.ButtonStyle.success, custom_id="equipe_aprovar")
    async def aprovar(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await require_module_enabled(interaction, "recruitment"):
            return
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return
        if not await interaction.client.has_access(interaction.user, interaction.guild):  # type: ignore[attr-defined]
            return await interaction.response.send_message(
                "❌ Apenas administradores/Cargo Master podem avaliar.", ephemeral=True
            )
        await interaction.response.defer(ephemeral=True)
        membro, cargo = await self._resolve_target(interaction)
        if membro and cargo:
            with contextlib.suppress(discord.Forbidden):
                await membro.add_roles(cargo, reason=f"Aprovado na Equipe por {interaction.user}")
        cid = membro.id if membro else (
            self.candidato_id or extract_candidate_id(interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None)
        )
        if cid:
            set_candidate_status(interaction.guild.id, cid, "clear")
        await self._post_result(interaction, True, membro, cargo)
        if membro:
            await send_approval_dm(interaction.client, interaction.guild, membro, cargo)
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if interaction.message:
            await interaction.message.edit(view=self)
        await interaction.followup.send("✅ Candidato aprovado!", ephemeral=True)

    @discord.ui.button(label="❌ Reprovar", style=discord.ButtonStyle.danger, custom_id="equipe_reprovar")
    async def reprovar(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await require_module_enabled(interaction, "recruitment"):
            return
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return
        if not await interaction.client.has_access(interaction.user, interaction.guild):  # type: ignore[attr-defined]
            return await interaction.response.send_message(
                "❌ Apenas administradores/Cargo Master podem avaliar.", ephemeral=True
            )
        await interaction.response.defer(ephemeral=True)
        membro, cargo = await self._resolve_target(interaction)
        cid = membro.id if membro else (
            self.candidato_id or extract_candidate_id(interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None)
        )
        if cid:
            set_candidate_status(interaction.guild.id, cid, "rejected")
        await self._post_result(interaction, False, membro, cargo)
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if interaction.message:
            await interaction.message.edit(view=self)
        await interaction.followup.send("❌ Candidato reprovado.", ephemeral=True)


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
        team_role_ids = {
            rid
            for rid in (config.recruitment_approved_role_id, config.recruitment_team_role_id)
            if rid
        }
        if team_role_ids and any(r.id in team_role_ids for r in interaction.user.roles):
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
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            interaction.guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, manage_channels=True, read_message_history=True
            ),
        }
        try:
            canal = await interaction.guild.create_text_channel(
                name=nome_canal,
                category=cat,
                overwrites=overwrites,
                reason=f"Formulário de Equipe por {interaction.user}",
            )
        except discord.Forbidden:
            return await interaction.followup.send("❌ Sem permissão para criar canais.", ephemeral=True)

        formularios_ativos.add(interaction.user.id)
        await interaction.followup.send(f"✅ Formulário criado! Acesse {canal.mention}.", ephemeral=True)
        cog = interaction.client.get_cog("Recruitment")  # type: ignore[attr-defined]
        if cog and hasattr(cog, "start_interview"):
            interaction.client.loop.create_task(cog.start_interview(canal, interaction.user))  # type: ignore[attr-defined]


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
