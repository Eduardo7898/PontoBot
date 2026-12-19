"""Views de gerenciamento de Módulos, Segurança e Boas-vindas."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from pontobot.utils.bot_personalization import get_system_color
from pontobot.utils.modules import (
    MODULES,
    MODULES_BY_KEY,
    get_guild_module_config,
    get_module_state,
    set_module_enabled,
    update_guild_module_config,
)
from pontobot.utils.views import OwnedView

from .security_view import SecurityConfigView
from .welcome_modal import DEFAULT_LEAVE_COLOR, DEFAULT_WELCOME_COLOR, LeaveVisualModal, WelcomeVisualModal

__all__ = ["ModulesManagerView", "SecurityConfigView", "WelcomeConfigView"]

if TYPE_CHECKING:
    from .cog import Management

VIEW_TIMEOUT = 300


def _fmt_toggle(val: bool) -> str:
    return "🟢 **Ativo**" if val else "🔴 **Desativado**"


def _fmt_ch(cid: int | None) -> str:
    return f"<#{cid}>" if cid else "`Não definido`"


class _BaseModuleSubView(OwnedView):
    def __init__(self, cog: Management, owner_id: int, lang: str) -> None:
        super().__init__(owner_id=owner_id, timeout=VIEW_TIMEOUT)
        self.cog = cog
        self.lang = lang

    def _add_back_btn(self, row: int) -> None:
        btn = discord.ui.Button(label="Voltar ao Menu", style=discord.ButtonStyle.secondary, emoji="⬅️", row=row)
        btn.callback = self._go_back
        self.add_item(btn)

    async def _go_back(self, inter: discord.Interaction) -> None:
        from .views import ManagementView

        await inter.response.edit_message(
            embed=self.cog.get_main_embed(lang=self.lang),
            view=ManagementView(self.cog, owner_id=self.owner_id, lang=self.lang),
        )
        self.stop()


class ModulesManagerView(_BaseModuleSubView):
    """Permite ativar/desativar os 5 módulos por servidor."""

    def __init__(self, cog: Management, owner_id: int, lang: str) -> None:
        super().__init__(cog, owner_id, lang)
        select = discord.ui.Select(
            placeholder="Selecione um módulo para ativar/desativar...",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label=m.name, value=m.key, description=m.description[:100], emoji=m.emoji)
                for m in MODULES
            ],
            row=0,
        )
        select.callback = self._on_select
        self.add_item(select)
        self._add_back_btn(row=2)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = await get_guild_module_config(guild.id)
        lines = []
        active = 0
        for mod in MODULES:
            state = get_module_state(cfg, mod.key)
            if state:
                active += 1
            lines.append(f"{mod.emoji} **{mod.name}** — {_fmt_toggle(state)}\n↳ *{mod.description}*")
        embed = discord.Embed(
            title=f"🧩 Gerenciador de Módulos | {guild.name}",
            description=f"Módulos ativos: **{active}/{len(MODULES)}**. Selecione um módulo abaixo para alternar.",
            color=get_system_color(),
        )
        embed.add_field(name="Módulos Disponíveis", value="\n".join(lines), inline=False)
        return embed

    def _invalidate_security_cache(self, guild_id: int) -> None:
        for cog_name in ("Security", "AntiNuke"):
            cog = self.cog.bot.get_cog(cog_name)
            if cog and hasattr(cog, "invalidate_guild_cache"):
                cog.invalidate_guild_cache(guild_id)

    async def _on_select(self, inter: discord.Interaction) -> None:
        if not inter.guild:
            return
        key = inter.data["values"][0]  # type: ignore[index]
        cfg = await get_guild_module_config(inter.guild.id)
        new_state = not get_module_state(cfg, key)
        await set_module_enabled(inter.guild.id, key, new_state)
        if key == "security":
            self._invalidate_security_cache(inter.guild.id)
        mod = MODULES_BY_KEY.get(key)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)
        if mod:
            await inter.followup.send(
                f"{mod.emoji} **{mod.name}** agora está {_fmt_toggle(new_state)}.", ephemeral=True
            )

    @discord.ui.button(label="Ativar Todos", style=discord.ButtonStyle.success, emoji="✅", row=1)
    async def enable_all(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        await update_guild_module_config(inter.guild.id, **{m.field_name: True for m in MODULES})
        self._invalidate_security_cache(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    @discord.ui.button(label="Desativar Todos", style=discord.ButtonStyle.danger, emoji="⛔", row=1)
    async def disable_all(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        await update_guild_module_config(inter.guild.id, **{m.field_name: False for m in MODULES})
        self._invalidate_security_cache(inter.guild.id)
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)


class WelcomeConfigView(_BaseModuleSubView):
    """Configurações do módulo Boas-vindas e Saídas."""

    def __init__(self, cog: Management, owner_id: int, lang: str) -> None:
        super().__init__(cog, owner_id, lang)
        w_ch = discord.ui.ChannelSelect(
            placeholder="Canal de Boas-vindas...", channel_types=[discord.ChannelType.text], row=0
        )
        l_ch = discord.ui.ChannelSelect(
            placeholder="Canal de Saídas...", channel_types=[discord.ChannelType.text], row=1
        )
        w_ch.callback = self._on_welcome_ch
        l_ch.callback = self._on_leave_ch
        self.add_item(w_ch)
        self.add_item(l_ch)
        self._add_back_btn(row=3)

    @staticmethod
    async def build_embed(guild: discord.Guild) -> discord.Embed:
        cfg = await get_guild_module_config(guild.id)
        color = cfg.welcome_embed_color if cfg.welcome_embed_color is not None else DEFAULT_WELCOME_COLOR
        image = (cfg.welcome_banner_url or "").strip()
        leave_color = cfg.leave_embed_color if cfg.leave_embed_color is not None else DEFAULT_LEAVE_COLOR
        leave_image = (cfg.leave_banner_url or "").strip()
        embed = discord.Embed(title=f"👋 Boas-vindas e Saídas | {guild.name}", color=color)
        embed.add_field(
            name="Configurações",
            value=(
                f"**Módulo:** {_fmt_toggle(cfg.mod_welcome_enabled)}\n"
                f"**Canal de Boas-vindas:** {_fmt_ch(cfg.welcome_channel_id)}\n"
                f"**Canal de Saídas:** {_fmt_ch(cfg.leave_channel_id)}"
            ),
            inline=False,
        )
        embed.add_field(
            name="Visual de Boas-vindas",
            value=f"🎨 **Cor:** `#{color:06X}`\n🖼️ **Imagem:** `{image if image else 'Sem imagem'}`",
            inline=False,
        )
        embed.add_field(
            name="Visual de Saídas",
            value=f"🎨 **Cor:** `#{leave_color:06X}`\n🖼️ **Imagem:** `{leave_image if leave_image else 'Sem imagem'}`",
            inline=False,
        )
        return embed

    @discord.ui.button(label="Editar Cor / Imagem Boas-vindas", style=discord.ButtonStyle.primary, emoji="🎨", row=2)
    async def open_visual_modal(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        color = cfg.welcome_embed_color if cfg.welcome_embed_color is not None else DEFAULT_WELCOME_COLOR
        image = (cfg.welcome_banner_url or "").strip()
        await inter.response.send_modal(WelcomeVisualModal(self, color, image))

    @discord.ui.button(label="Editar Cor / Imagem Saídas", style=discord.ButtonStyle.primary, emoji="🎨", row=2)
    async def open_leave_visual_modal(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        cfg = await get_guild_module_config(inter.guild.id)
        color = cfg.leave_embed_color if cfg.leave_embed_color is not None else DEFAULT_LEAVE_COLOR
        image = (cfg.leave_banner_url or "").strip()
        await inter.response.send_modal(LeaveVisualModal(self, color, image))

    @discord.ui.button(label="Remover Imagem Saídas", style=discord.ButtonStyle.secondary, emoji="🗑️", row=2)
    async def remove_leave_image(self, inter: discord.Interaction, button: discord.ui.Button) -> None:
        if not inter.guild:
            return
        await update_guild_module_config(inter.guild.id, leave_banner_url="")
        await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_welcome_ch(self, inter: discord.Interaction) -> None:
        if inter.guild:
            await update_guild_module_config(inter.guild.id, welcome_channel_id=int(inter.data["values"][0]))  # type: ignore[index]
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)

    async def _on_leave_ch(self, inter: discord.Interaction) -> None:
        if inter.guild:
            await update_guild_module_config(inter.guild.id, leave_channel_id=int(inter.data["values"][0]))  # type: ignore[index]
            await inter.response.edit_message(embed=await self.build_embed(inter.guild), view=self)
