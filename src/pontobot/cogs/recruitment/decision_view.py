"""View de decisão (aprovar/reprovar) de candidaturas de Recrutamento de Equipe."""

from __future__ import annotations

import contextlib

import discord

from pontobot.utils.modules import get_guild_module_config, require_module_enabled

from .dm_views import get_guild_now, send_approval_dm
from .helpers import extract_candidate_id, set_candidate_status


class DecisaoCandidaturaView(discord.ui.View):
    def __init__(self, candidato_id: int | None = None) -> None:
        super().__init__(timeout=None)
        self.candidato_id = candidato_id

    async def _resolve_target(
        self, interaction: discord.Interaction
    ) -> tuple[discord.Member | None, discord.Role | None]:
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
        embed = interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None
        cid = membro.id if membro else (self.candidato_id or extract_candidate_id(embed))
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
        embed = interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None
        cid = membro.id if membro else (self.candidato_id or extract_candidate_id(embed))
        if cid:
            set_candidate_status(interaction.guild.id, cid, "rejected")
        await self._post_result(interaction, False, membro, cargo)
        for item in self.children:
            if isinstance(item, discord.ui.Button):
                item.disabled = True
        if interaction.message:
            await interaction.message.edit(view=self)
        await interaction.followup.send("❌ Candidato reprovado.", ephemeral=True)
