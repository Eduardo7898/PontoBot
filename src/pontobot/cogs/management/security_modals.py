"""Modais de configuração avançada do Anti-Nuke (parâmetros, limites e whitelist)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import discord

from pontobot.cogs.security.antinuke_helpers import (
    ANTINUKE_THRESHOLDS,
    parse_action_limits,
    parse_id_list,
)
from pontobot.utils.modules import get_guild_module_config, update_guild_module_config

if TYPE_CHECKING:
    from .security_view import SecurityConfigView


def _parse_csv_ids(raw: str) -> list[int]:
    ids: list[int] = []
    for part in raw.replace("\n", ",").split(","):
        cleaned = part.strip().strip("<@!&>")
        if cleaned.isdigit():
            val = int(cleaned)
            if val not in ids:
                ids.append(val)
    return ids


class AntiNukeParamsModal(discord.ui.Modal, title="Configurar Parâmetros Anti-Nuke"):
    window_input = discord.ui.TextInput(
        label="Janela deslizante (segundos)",
        placeholder="Ex: 10",
        required=True,
        max_length=4,
    )
    timeout_input = discord.ui.TextInput(
        label="Duração do Timeout (minutos)",
        placeholder="Ex: 30",
        required=True,
        max_length=5,
    )
    limits_input = discord.ui.TextInput(
        label="Limites por ação (chave=valor por linha)",
        placeholder="channel_delete=3\nrole_delete=3\nmember_ban=3",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=600,
    )

    def __init__(
        self,
        parent_view: SecurityConfigView,
        window_seconds: int,
        timeout_minutes: int,
        limits_raw: str | None,
    ) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.window_input.default = str(window_seconds)
        self.timeout_input.default = str(timeout_minutes)
        current = parse_action_limits(limits_raw)
        self.limits_input.default = "\n".join(f"{k}={v}" for k, v in current.items())

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        try:
            window = int(str(self.window_input.value).strip())
            timeout_min = int(str(self.timeout_input.value).strip())
        except ValueError:
            return await interaction.response.send_message(
                "⚠️ Janela e duração do timeout devem ser números inteiros.",
                ephemeral=True,
            )
        if not (3 <= window <= 120) or not (1 <= timeout_min <= 40320):
            return await interaction.response.send_message(
                "⚠️ Use janela entre `3` e `120`s e timeout entre `1` e `40320` min.",
                ephemeral=True,
            )

        parsed_limits: dict[str, int] = {}
        for line in str(self.limits_input.value or "").splitlines():
            line = line.strip()
            if not line or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            if k in ANTINUKE_THRESHOLDS and v.strip().isdigit() and int(v.strip()) >= 1:
                parsed_limits[k] = int(v.strip())

        await update_guild_module_config(
            interaction.guild.id,
            antinuke_window_seconds=window,
            antinuke_timeout_minutes=timeout_min,
            antinuke_action_limits=json.dumps(parsed_limits),
        )
        self.parent_view._invalidate_caches(interaction.guild.id)
        await interaction.response.edit_message(
            embed=await self.parent_view.build_embed(interaction.guild),
            view=self.parent_view,
        )


class AntiNukeWhitelistModal(discord.ui.Modal, title="Whitelist Anti-Nuke"):
    users_input = discord.ui.TextInput(
        label="IDs de Usuários na Whitelist (por vírgula)",
        placeholder="Ex: 123456789012345678, 987654321098765432",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=1000,
    )
    roles_input = discord.ui.TextInput(
        label="IDs de Cargos na Whitelist (por vírgula)",
        placeholder="Ex: 111222333444555666",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=1000,
    )

    def __init__(self, parent_view: SecurityConfigView, users_raw: str | None, roles_raw: str | None) -> None:
        super().__init__()
        self.parent_view = parent_view
        self.users_input.default = ", ".join(str(x) for x in parse_id_list(users_raw))
        self.roles_input.default = ", ".join(str(x) for x in parse_id_list(roles_raw))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return
        users = _parse_csv_ids(str(self.users_input.value or ""))
        roles = _parse_csv_ids(str(self.roles_input.value or ""))
        await update_guild_module_config(
            interaction.guild.id,
            antinuke_whitelist_users=json.dumps(users),
            antinuke_whitelist_roles=json.dumps(roles),
        )
        self.parent_view._invalidate_caches(interaction.guild.id)
        cfg = await get_guild_module_config(interaction.guild.id)
        _ = cfg
        await interaction.response.edit_message(
            embed=await self.parent_view.build_embed(interaction.guild),
            view=self.parent_view,
        )
