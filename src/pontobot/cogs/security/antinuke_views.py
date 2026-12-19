"""Componentes V2 de alerta e ações rápidas do Anti-Nuke."""

from __future__ import annotations

import contextlib
import time
from typing import TYPE_CHECKING

import discord

from .antinuke_recovery import RecoveryReport
from .helpers import AntiSpamNoticeView

if TYPE_CHECKING:
    from pontobot import PontoBot


class AntiNukeAlertView(discord.ui.LayoutView):
    """Contêiner V2 para alertas Anti-Nuke com botões rápidos e relatório de restauração."""

    def __init__(
        self,
        bot: PontoBot,
        title: str,
        description: str,
        guild_name: str,
        accent_color: int,
        *,
        unix_ts: int | None = None,
        offender_id: int,
        removed_role_ids: list[int] | None = None,
        timeout_applied: bool = False,
        report: RecoveryReport | None = None,
    ) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.guild_name = guild_name
        self.accent_color = accent_color
        self.offender_id = offender_id
        self.removed_role_ids = list(removed_role_ids or [])
        self.timeout_applied = timeout_applied
        self.report = report or RecoveryReport()

        ts = unix_ts if unix_ts is not None else int(time.time())
        body = f"### {title}\n{description}" if title else description
        footer = f"-# Sistema de Segurança • {guild_name} • <t:{ts}:F>"

        btn_restored = discord.ui.Button(
            label="Ver Restaurados",
            style=discord.ButtonStyle.secondary,
            emoji="♻️",
            disabled=not self.report.has_entries,
        )
        btn_lockdown = discord.ui.Button(
            label="Ativar Lockdown",
            style=discord.ButtonStyle.danger,
            emoji="🔒",
        )
        btn_revert = discord.ui.Button(
            label="Reverter Punição",
            style=discord.ButtonStyle.success,
            emoji="↩️",
            disabled=not (self.removed_role_ids or self.timeout_applied),
        )

        btn_restored.callback = self._on_view_restored
        btn_lockdown.callback = self._on_lockdown
        btn_revert.callback = self._on_revert

        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(body),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.TextDisplay(footer),
                discord.ui.ActionRow(btn_restored, btn_lockdown, btn_revert),
                accent_color=accent_color,
            )
        )

    async def _check_staff(self, interaction: discord.Interaction) -> bool:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return False
        if await self.bot.has_access(interaction.user, interaction.guild):
            return True
        await interaction.response.send_message(
            "❌ Apenas administradores ou o cargo mestre podem executar esta ação.",
            ephemeral=True,
        )
        return False

    async def _on_view_restored(self, interaction: discord.Interaction) -> None:
        view = AntiSpamNoticeView(
            "♻️ Itens Restaurados (Auto-Recovery)",
            self.report.detail_text(),
            self.guild_name,
            accent_color=self.accent_color,
            unix_ts=int(time.time()),
        )
        await interaction.response.send_message(view=view, ephemeral=True)

    async def _on_lockdown(self, interaction: discord.Interaction) -> None:
        if not await self._check_staff(interaction) or not interaction.guild:
            return
        await interaction.response.defer(ephemeral=True)
        locked = 0
        failed = 0
        everyone = interaction.guild.default_role
        reason = f"Lockdown Anti-Nuke ativado por {interaction.user}."
        for ch in interaction.guild.text_channels:
            try:
                ov = ch.overwrites_for(everyone)
                if ov.send_messages is not False:
                    ov.send_messages = False
                    await ch.set_permissions(everyone, overwrite=ov, reason=reason)
                    locked += 1
            except (discord.Forbidden, discord.HTTPException):
                failed += 1
        await interaction.followup.send(
            f"🔒 Lockdown ativado: **{locked}** canal(is) travado(s) para `@everyone`"
            + (f" (**{failed}** falha(s))." if failed else "."),
            ephemeral=True,
        )

    async def _on_revert(self, interaction: discord.Interaction) -> None:
        if not await self._check_staff(interaction) or not interaction.guild:
            return
        guild = interaction.guild
        member = guild.get_member(self.offender_id)
        if member is None:
            with contextlib.suppress(discord.NotFound, discord.Forbidden, discord.HTTPException):
                member = await guild.fetch_member(self.offender_id)
        if member is None:
            return await interaction.response.send_message(
                "❌ Membro não encontrado no servidor para reverter a punição.",
                ephemeral=True,
            )

        actions: list[str] = []
        reason = f"Reversão de punição Anti-Nuke por {interaction.user}."
        if self.timeout_applied and member.is_timed_out():
            with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                await member.timeout(None, reason=reason)
                actions.append("timeout removido")

        if self.removed_role_ids:
            roles_to_add = [r for rid in self.removed_role_ids if (r := guild.get_role(rid)) is not None]
            if roles_to_add:
                with contextlib.suppress(discord.Forbidden, discord.HTTPException):
                    await member.add_roles(*roles_to_add, reason=reason)
                    actions.append(f"{len(roles_to_add)} cargo(s) restaurado(s)")

        msg = (
            f"↩️ Punição revertida para {member.mention}: {', '.join(actions)}."
            if actions
            else "⚠️ Nenhuma punição pôde ser revertida (verifique permissões/hierarquia)."
        )
        await interaction.response.send_message(msg, ephemeral=True)


async def send_antinuke_alert(
    bot: PontoBot,
    guild: discord.Guild,
    log_channel_id: int | None,
    description: str,
    accent_color: int,
    *,
    offender_id: int,
    removed_role_ids: list[int],
    timeout_applied: bool,
    report: RecoveryReport,
) -> None:
    """Envia o alerta visual V2 do Anti-Nuke ao canal de logs configurado."""
    log_channel = guild.get_channel(log_channel_id) if log_channel_id else None
    if not isinstance(log_channel, discord.TextChannel):
        return
    view = AntiNukeAlertView(
        bot,
        "🚨 Ação Anti-Nuke Executada",
        description,
        guild.name,
        accent_color,
        unix_ts=int(time.time()),
        offender_id=offender_id,
        removed_role_ids=removed_role_ids,
        timeout_applied=timeout_applied,
        report=report,
    )
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await log_channel.send(view=view, allowed_mentions=discord.AllowedMentions(users=True))
