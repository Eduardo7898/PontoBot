"""Cog de Recrutamento de Equipe, com lógica portada do ModBot."""

from __future__ import annotations

import asyncio
import contextlib
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from pontobot.utils.modules import get_guild_module_config, require_module_enabled

from .helpers import (
    check_roblox_user,
    clear_all_candidate_statuses,
    format_block,
    formularios_ativos,
    get_panel_color,
    load_questions,
    save_submission_json,
    set_candidate_status,
    set_recruitment_form_open,
)
from .views import DecisaoCandidaturaView, PainelEquipeLayout

if TYPE_CHECKING:
    from pontobot import PontoBot


class Recruitment(commands.Cog):
    """Gerencia painéis, entrevistas e candidaturas para a Equipe."""

    def __init__(self, bot: PontoBot) -> None:
        self.bot = bot

    async def _delete_channel(self, canal: discord.TextChannel, motivo: str) -> None:
        with contextlib.suppress(discord.Forbidden, discord.NotFound):
            await canal.delete(reason=motivo)

    async def start_interview(self, canal: discord.TextChannel, candidato: discord.Member) -> None:
        """Executa o fluxo de entrevista do ModBot dentro do canal privado."""
        perguntas = load_questions()
        if not perguntas:
            await canal.send("⚠️ Nenhuma pergunta configurada em `questions.json`.")
            formularios_ativos.discard(candidato.id)
            return

        respostas: list[tuple[str, str]] = []
        config = await get_guild_module_config(canal.guild.id)
        panel_color = get_panel_color(canal.guild.id)

        def check(m: discord.Message) -> bool:
            return m.author.id == candidato.id and m.channel.id == canal.id and not m.author.bot

        try:
            await canal.send(
                f"👋 Olá {candidato.mention}! Bem-vindo ao seu formulário de candidatura para a Equipe de **{candidato.guild.name}**.\n"
                "Responda cada pergunta abaixo enviando uma mensagem neste canal. *(Digite `cancelar` a qualquer momento para encerrar)*."
            )
            for idx, pergunta in enumerate(perguntas, start=1):
                await canal.send(
                    embed=discord.Embed(
                        title=f"Pergunta {idx} de {len(perguntas)}",
                        description=pergunta,
                        color=panel_color,
                    )
                )
                try:
                    msg = await self.bot.wait_for("message", timeout=600.0, check=check)
                except TimeoutError:
                    await canal.send(
                        "⏰ Tempo esgotado (10 minutos sem resposta). Este canal será excluído em 10 segundos."
                    )
                    await asyncio.sleep(10)
                    await self._delete_channel(canal, "Tempo limite da candidatura expirado")
                    return

                if msg.content.strip().lower() == "cancelar":
                    await canal.send("❌ Candidatura cancelada. Este canal será excluído em 5 segundos.")
                    await asyncio.sleep(5)
                    await self._delete_channel(canal, "Candidatura cancelada pelo usuário")
                    return

                respostas.append((pergunta, msg.content.strip() or "[Anexo/Sem texto]"))

            save_submission_json(canal.guild.id, candidato.id, str(candidato), respostas)

            ans_ch = (
                canal.guild.get_channel(config.recruitment_answers_channel_id)
                if config.recruitment_answers_channel_id
                else None
            )
            if isinstance(ans_ch, discord.TextChannel):
                nick = respostas[0][1] if respostas else "Não informado"
                ficha = discord.Embed(
                    title="📋 Nova Candidatura — Equipe",
                    color=panel_color,
                    timestamp=discord.utils.utcnow(),
                )
                ficha.set_author(
                    name=f"{candidato.display_name} ({candidato.id})", icon_url=candidato.display_avatar.url
                )
                ficha.add_field(name="👤 Usuário", value=f"{candidato.mention}\n({candidato.id})", inline=False)

                if config.recruitment_roblox_enabled:
                    conta = await check_roblox_user(nick.strip())
                    if conta:
                        ficha.add_field(
                            name="✅ Conta Roblox Verificada",
                            value=format_block(f"{conta.get('name')} (ID: {conta.get('id')})"),
                            inline=False,
                        )
                    else:
                        ficha.add_field(
                            name="⚠️ Conta Roblox não encontrada",
                            value=f"Não foi possível verificar a conta **{nick}** na API do Roblox.",
                            inline=False,
                        )
                else:
                    ficha.add_field(name="🎮 Identificação", value=format_block(nick), inline=False)

                for perg, resp in respostas:
                    clean_title = perg.replace("**", "").replace("*", "")[:256]
                    ficha.add_field(name=clean_title, value=format_block(resp), inline=False)

                mencao = f"<@&{config.recruitment_team_role_id}>" if config.recruitment_team_role_id else None
                await ans_ch.send(content=mencao, embed=ficha, view=DecisaoCandidaturaView(candidato.id))
                set_candidate_status(canal.guild.id, candidato.id, "pending")

            await canal.send(
                f"✅ **Formulário concluído!** Suas respostas foram enviadas para a equipe de **{candidato.guild.name}**.\n"
                "Este canal será fechado automaticamente em 10 segundos."
            )
            await asyncio.sleep(10)
            await self._delete_channel(canal, "Formulário de candidatura concluído")
        finally:
            formularios_ativos.discard(candidato.id)

    @app_commands.command(
        name="painel_equipe", description="Envia o painel de candidatura para a Equipe no canal atual."
    )
    @app_commands.guild_only()
    async def painel_equipe(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "recruitment"):
            return
        if not await self.bot.has_access(interaction.user, interaction.guild):
            return await interaction.response.send_message("❌ Sem permissão.", ephemeral=True)
        if not isinstance(interaction.channel, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message("❌ Canal inválido.", ephemeral=True)
        try:
            await interaction.channel.send(view=PainelEquipeLayout.for_guild(interaction.guild))
            await interaction.response.send_message("✅ Painel de candidatura para Equipe enviado!", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("❌ Sem permissão para enviar mensagens aqui.", ephemeral=True)

    @app_commands.command(name="reset_form_equipe", description="Reseta todas as candidaturas de Equipe em andamento.")
    @app_commands.guild_only()
    async def reset_form_equipe(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "recruitment"):
            return
        if not await self.bot.has_access(interaction.user, interaction.guild):
            return await interaction.response.send_message("❌ Sem permissão.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        ativos = len(formularios_ativos)
        formularios_ativos.clear()
        clear_all_candidate_statuses(interaction.guild.id)
        config = await get_guild_module_config(interaction.guild.id)
        form_cat_id = config.recruitment_form_category_id
        removidos = 0
        for canal in list(interaction.guild.text_channels):
            if not canal.name.startswith("form-"):
                continue
            in_form_cat = form_cat_id is not None and canal.category_id == form_cat_id
            has_marker = (canal.topic or "").startswith("Formulário de recrutamento")
            if form_cat_id is not None and not in_form_cat and not has_marker:
                continue
            with contextlib.suppress(discord.Forbidden, discord.NotFound):
                await canal.delete(reason=f"Reset de candidaturas por {interaction.user}")
                removidos += 1
        await interaction.followup.send(
            f"✅ Candidaturas resetadas! ({ativos} bloqueio(s) limpo(s) e {removidos} canal(is) `#form-*` removido(s).)",
            ephemeral=True,
        )

    @app_commands.command(
        name="form_equipe",
        description="Abre ou fecha o formulário de recrutamento para a Equipe neste servidor.",
    )
    @app_commands.guild_only()
    @app_commands.describe(aberto="True para abrir o formulário, False para fechar")
    async def form_equipe(self, interaction: discord.Interaction, aberto: bool) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Use em um servidor.", ephemeral=True)
        if not await require_module_enabled(interaction, "recruitment"):
            return
        if not await self.bot.has_access(interaction.user, interaction.guild):
            return await interaction.response.send_message("❌ Sem permissão.", ephemeral=True)
        status = set_recruitment_form_open(interaction.guild.id, aberto)
        status_txt = "🟢 **ABERTO** (`True`)" if status else "🔴 **FECHADO** (`False`)"
        await interaction.response.send_message(
            f"📋 Formulário de recrutamento definido como: {status_txt}.",
            ephemeral=True,
        )
