# cogs/management/views.py
import contextlib
import logging
from typing import TYPE_CHECKING

import discord

from pontobot.i18n import resolve_lang, t
from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.updater import build_progress_bar, run_bot_update, schedule_service_restart
from pontobot.utils.views import OwnedView

from .extra_views import RecruitmentConfigView, TicketsConfigView
from .module_views import ModulesManagerView, SecurityConfigView, WelcomeConfigView
from .personalization_view import PersonalizationConfigView
from .presence_view import PresenceConfigView

if TYPE_CHECKING:
    from .cog import Management

logger = logging.getLogger(__name__)
VIEW_TIMEOUT = 300


class ManagementView(OwnedView):
    """Main administrative dashboard view."""

    def __init__(self, cog: "Management", owner_id: int, lang: str = "en"):
        super().__init__(owner_id=owner_id, timeout=VIEW_TIMEOUT)
        self.cog = cog
        self.lang = lang

        self.dropdown = discord.ui.Select(
            placeholder=t("management.category_placeholder", lang=lang),
            min_values=1,
            max_values=1,
            row=0,
            options=[
                discord.SelectOption(
                    label="Módulos (Ativar / Desativar)",
                    description="Ativar ou desativar Segurança, Tickets, Presença, Boas-vindas e Equipe",
                    value="Modules",
                    emoji="🧩",
                ),
                discord.SelectOption(
                    label="Config: Sistema de Segurança",
                    description="Configurar Anti-Raid, Anti-Spam e canal de alertas",
                    value="Security",
                    emoji="🛡️",
                ),
                discord.SelectOption(
                    label="Config: Sistema de Tickets",
                    description="Configurar categorias, cargo de suporte e canal de logs",
                    value="Tickets",
                    emoji="🎫",
                ),
                discord.SelectOption(
                    label="Config: Sistema de Presença",
                    description="Configurar canal de ponto, cargo especial e status do módulo",
                    value="Presence",
                    emoji="⏰",
                ),
                discord.SelectOption(
                    label="Config: Boas-vindas e Saídas",
                    description="Configurar canais de entrada e saída de membros",
                    value="Welcome",
                    emoji="👋",
                ),
                discord.SelectOption(
                    label="Config: Recrutamento de Equipe",
                    description="Configurar canais, categoria e cargo de aprovação da Equipe",
                    value="Recruitment",
                    emoji="📋",
                ),
                discord.SelectOption(
                    label="Personalização",
                    description="Cor do sistema (painéis gerais) e frases de Status / Transmitindo",
                    value="Personalization",
                    emoji="🎨",
                ),
                discord.SelectOption(
                    label=t("management.cat_activity_logs", lang=lang),
                    description=t("management.cat_activity_logs_desc", lang=lang),
                    value="Bot Activity Logs",
                    emoji="📜",
                ),
            ],
        )
        self.dropdown.callback = self._dropdown_callback
        self.add_item(self.dropdown)

        self.home_button.label = t("management.btn_home_menu", lang=lang)
        self.close_button.label = t("management.btn_close_console", lang=lang)

    def _disable_all_items(self):
        for item in self.children:
            if hasattr(item, "disabled"):
                item.disabled = True

    async def _dropdown_callback(self, inter: discord.Interaction):
        lang = resolve_lang(locale=inter.locale, ephemeral=True)
        embed = discord.Embed().set_footer(
            text=t("management.requested_by", lang=lang, user=inter.user.name), icon_url=inter.user.display_avatar.url
        )
        target_view = self

        match self.dropdown.values[0]:
            case "Modules" if inter.guild:
                embed = await ModulesManagerView.build_embed(inter.guild)
                target_view = ModulesManagerView(self.cog, owner_id=self.owner_id, lang=lang)

            case "Security" if inter.guild:
                embed = await SecurityConfigView.build_embed(inter.guild)
                target_view = SecurityConfigView(self.cog, owner_id=self.owner_id, lang=lang)

            case "Tickets" if inter.guild:
                embed = await TicketsConfigView.build_embed(inter.guild)
                target_view = TicketsConfigView(self.cog, owner_id=self.owner_id, lang=lang, guild_id=inter.guild.id)

            case "Presence" if inter.guild:
                embed = await PresenceConfigView.build_embed(inter.guild)
                target_view = PresenceConfigView(self.cog, owner_id=self.owner_id, lang=lang)

            case "Welcome" if inter.guild:
                embed = await WelcomeConfigView.build_embed(inter.guild)
                target_view = WelcomeConfigView(self.cog, owner_id=self.owner_id, lang=lang)

            case "Recruitment" if inter.guild:
                embed = await RecruitmentConfigView.build_embed(inter.guild)
                target_view = RecruitmentConfigView(self.cog, owner_id=self.owner_id, lang=lang)

            case "Personalization" if inter.guild:
                embed = await PersonalizationConfigView.build_embed(inter.guild)
                target_view = PersonalizationConfigView(self.cog, owner_id=self.owner_id, lang=lang)

            case "Bot Activity Logs":
                embed.title = t("management.logs_title", lang=lang)
                embed.description = f"```yaml\n{self.cog._get_last_logs()}```"
                embed.color = get_system_color()

        await inter.response.edit_message(embed=embed, view=target_view)

    @discord.ui.button(label="Home Menu", style=discord.ButtonStyle.secondary, emoji="🏠", row=1)
    async def home_button(self, inter: discord.Interaction, button: discord.ui.Button):
        lang = resolve_lang(locale=inter.locale, ephemeral=True)
        await inter.response.edit_message(embed=self.cog.get_main_embed(lang=lang), view=self)

    @discord.ui.button(label="Close Console", style=discord.ButtonStyle.gray, emoji="🔒", row=1)
    async def close_button(self, inter: discord.Interaction, button: discord.ui.Button):
        lang = resolve_lang(locale=inter.locale, ephemeral=True)
        self._disable_all_items()
        await inter.response.edit_message(content=t("management.session_closed", lang=lang), embed=None, view=self)
        self.stop()

    @discord.ui.button(label="Atualizar Bot", style=discord.ButtonStyle.success, emoji="🔄", row=1)
    async def update_bot_button(self, inter: discord.Interaction, button: discord.ui.Button):
        if not inter.guild or not isinstance(inter.user, discord.Member):
            return await inter.response.send_message("❌ Use este comando em um servidor.", ephemeral=True)
        if not await self.cog.bot.has_access(inter.user, inter.guild):
            return await inter.response.send_message("❌ Sem permissão para atualizar o bot.", ephemeral=True)

        await inter.response.defer()
        guild_name = inter.guild.name

        async def _on_progress(percent: int, status_text: str) -> None:
            bar = build_progress_bar(percent)
            embed = discord.Embed(
                title=f"🔄 Atualizando PontoBot | {guild_name}",
                description=f"{bar}\n\n⏳ {status_text}",
                color=get_system_color(),
            )
            embed.set_footer(text="Sistema de Atualização • PontoBot")
            with contextlib.suppress(discord.HTTPException):
                await inter.edit_original_response(embed=embed, view=None)

        ok, summary, needs_restart = await run_bot_update(_on_progress)
        final_bar = build_progress_bar(100 if ok else 0)
        final_embed = discord.Embed(
            title=f"{'✅' if ok else '❌'} Atualização do PontoBot | {guild_name}",
            description=f"{final_bar}\n\n{summary}",
            color=discord.Color.green() if ok else discord.Color.red(),
        )
        if ok and needs_restart and schedule_service_restart("pontobot.service", delay_seconds=1.5):
            final_embed.add_field(
                name="🔁 Reinício Automático",
                value="O serviço `pontobot.service` será reiniciado em ~1.5s com a nova versão.",
                inline=False,
            )
        with contextlib.suppress(discord.HTTPException):
            await inter.edit_original_response(embed=final_embed, view=self)
