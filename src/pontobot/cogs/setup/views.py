# cogs/setup/views.py
import logging
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord

from pontobot.utils.views import OwnedView

if TYPE_CHECKING:
    from pontobot import PontoBot

logger = logging.getLogger(__name__)


class TimezoneModal(discord.ui.Modal):
    def __init__(self, wizard_view: "SetupWizardView"):
        super().__init__(title="Configuração de Fuso Horário")
        self.wizard_view = wizard_view

        self.tz_input = discord.ui.TextInput(
            label="Fuso Horário (formato IANA)",
            placeholder="ex: America/Sao_Paulo, Europe/Lisbon, UTC",
            default="America/Sao_Paulo",
            max_length=50,
        )
        self.add_item(self.tz_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        tz_str = self.tz_input.value.strip()
        try:
            ZoneInfo(tz_str)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            await interaction.response.send_message(
                f"❌ Fuso horário inválido: `{tz_str}`. Por favor, insira um identificador Fuso Horário IANA válido (ex: `America/Sao_Paulo`, `Europe/Lisbon`).",
                ephemeral=True,
            )
            return

        self.wizard_view.timezone = tz_str
        await self.wizard_view._finish_setup(interaction)


class ReconfigureConfirmationView(OwnedView):
    """View asking for confirmation before reconfiguring an existing guild setup."""

    def __init__(self, bot: "PontoBot", author_id: int):
        super().__init__(owner_id=author_id, timeout=60)
        self.bot = bot

    @discord.ui.button(label="Reconfigurar Bot", style=discord.ButtonStyle.danger, custom_id="confirm_reconfig")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        wizard = SetupWizardView(self.bot, author_id=self.owner_id)
        await interaction.response.edit_message(
            content="Vamos reconfigurar o PontoBot! Primeiro, selecione o **Cargo Master** (o cargo que gerenciará o sistema).",
            view=wizard,
        )

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary, custom_id="cancel_reconfig")
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.edit_message(
            content="⚙️ Configuração cancelada. A configuração existente foi mantida.",
            view=None,
        )


class SetupWizardView(OwnedView):
    def __init__(self, bot: "PontoBot", author_id: int):
        super().__init__(owner_id=author_id, timeout=300)
        self.bot = bot

        # Configuration state
        self.master_role_id = None
        self.special_role_id = None
        self.clock_channel_id = None
        self.timezone = "America/Sao_Paulo"

        # Initialize Step 1
        self.add_item(discord.ui.RoleSelect(placeholder="Selecione o Cargo Master...", custom_id="select_master"))

    def _update_view(self, interaction: discord.Interaction, content: str, item: discord.ui.Item):
        """Helper method to clear items, add a new component, and edit the message."""
        self.clear_items()
        self.add_item(item)
        return interaction.response.edit_message(content=content, view=self)

    async def _handle_master(self, interaction: discord.Interaction, values: list):
        self.master_role_id = int(values[0])

        await self._update_view(
            interaction,
            content="Ótimo! Agora, selecione o **Cargo Especial**.",
            item=discord.ui.RoleSelect(placeholder="Selecione o Cargo Especial...", custom_id="select_special"),
        )

    async def _handle_special(self, interaction: discord.Interaction, values: list):
        self.special_role_id = int(values[0])

        await self._update_view(
            interaction,
            content="Incrível. Em seguida, escolha o **canal de texto** onde os pontos serão registrados.",
            item=discord.ui.ChannelSelect(
                placeholder="Selecione o canal de registro...",
                channel_types=[discord.ChannelType.text],
                custom_id="select_channel",
            ),
        )

    async def _handle_channel(self, interaction: discord.Interaction, values: list):
        self.clock_channel_id = int(values[0])

        timezone_select = discord.ui.Select(
            placeholder="Selecione o seu Fuso Horário...",
            options=[
                discord.SelectOption(label="Brasilia (America/Sao_Paulo)", value="America/Sao_Paulo"),
                discord.SelectOption(label="Amazonas (America/Manaus)", value="America/Manaus"),
                discord.SelectOption(label="Fernando de Noronha (America/Noronha)", value="America/Noronha"),
                discord.SelectOption(label="New York (America/New_York)", value="America/New_York"),
                discord.SelectOption(label="London (Europe/London)", value="Europe/London"),
                discord.SelectOption(label="Paris (Europe/Paris)", value="Europe/Paris"),
                discord.SelectOption(label="UTC (Coordinated Universal Time)", value="UTC"),
                discord.SelectOption(label="Outro (Fuso Horário IANA Personalizado...)", value="custom"),
            ],
            custom_id="select_timezone",
        )
        await self._update_view(
            interaction,
            content="Quase lá! Por fim, selecione o **fuso horário** do seu servidor.",
            item=timezone_select,
        )

    async def _handle_timezone(self, interaction: discord.Interaction, values: list):
        tz_str = values[0]
        if tz_str == "custom":
            await interaction.response.send_modal(TimezoneModal(wizard_view=self))
            return

        try:
            ZoneInfo(tz_str)
        except (ZoneInfoNotFoundError, ValueError, KeyError):
            await interaction.response.send_message(
                f"❌ Fuso horário inválido: `{tz_str}`. Por favor, insira um identificador Fuso Horário IANA válido (ex: `America/Sao_Paulo`, `Europe/Lisbon`).",
                ephemeral=True,
            )
            return

        self.timezone = tz_str
        await self._finish_setup(interaction)

    async def _finish_setup(self, interaction: discord.Interaction):
        try:
            await self.bot.db.add_guild(
                guild_id=interaction.guild.id,
                master_role_id=self.master_role_id,
                special_role_id=self.special_role_id,
                clock_channel_id=self.clock_channel_id,
                timezone=self.timezone,
            )
            self.bot.dispatch("guild_setup", interaction.guild)

            self.clear_items()
            await interaction.response.edit_message(
                content="✅ **Configuração Concluída!** Seu servidor foi registrado com sucesso no banco de dados.",
                view=self,
            )
        except Exception as e:
            logger.error("Erro ao salvar configuração do servidor: %s", e)
            await interaction.response.edit_message(
                content="❌ Ocorreu um erro ao salvar a configuração. Por favor, tente novamente mais tarde.",
                view=None,
            )
        finally:
            self.stop()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False

        custom_id = interaction.data.get("custom_id")
        values = interaction.data.get("values", [])

        if not values:
            return True

        handlers = {
            "select_master": self._handle_master,
            "select_special": self._handle_special,
            "select_channel": self._handle_channel,
            "select_timezone": self._handle_timezone,
        }

        handler = handlers.get(custom_id)
        if handler:
            await handler(interaction, values)

        return True
