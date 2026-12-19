"""Configuração de textos e botões (opções) do painel de tickets por servidor."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import discord

from .helpers import DEFAULT_PANEL_DESC, PANEL_COLOR, get_runtime_settings, save_runtime_settings

logger = logging.getLogger(__name__)

DEFAULT_TICKET_OPTIONS: list[dict[str, str]] = [
    {
        "value": "duvidas",
        "label": "Dúvidas",
        "emoji": "❓",
        "description": "Esclarecimentos e orientações",
    },
    {
        "value": "parcerias",
        "label": "Parcerias",
        "emoji": "🤝",
        "description": "Propostas de colaboração",
    },
    {
        "value": "denuncias",
        "label": "Denúncias",
        "emoji": "🚨",
        "description": "Reporte de infrações e problemas",
    },
]


def get_panel_description(guild_id: int) -> str:
    """Retorna o texto central customizado do painel de tickets ou o padrão."""
    custom = get_runtime_settings(guild_id).get("panel_desc")
    if isinstance(custom, str) and custom.strip():
        return custom.strip()
    return DEFAULT_PANEL_DESC


def get_ticket_options(guild_id: int) -> list[dict[str, str]]:
    """Retorna a lista de botões/opções de ticket configurados para o servidor."""
    raw = get_runtime_settings(guild_id).get("ticket_options")
    if isinstance(raw, list) and raw:
        cleaned: list[dict[str, str]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            val = str(item.get("value", "")).strip()
            lbl = str(item.get("label", "")).strip()
            if not val or not lbl:
                continue
            cleaned.append(
                {
                    "value": val[:100],
                    "label": lbl[:80],
                    "emoji": str(item.get("emoji", "")).strip()[:16],
                    "description": str(item.get("description", "")).strip()[:100],
                    "ticket_message": str(item.get("ticket_message", "")).strip()[:2000],
                }
            )
        if cleaned:
            return cleaned
    return [dict(o) for o in DEFAULT_TICKET_OPTIONS]


def save_ticket_options(guild_id: int, options: list[dict[str, str]]) -> None:
    """Salva a lista de botões/opções de ticket do servidor."""
    save_runtime_settings(guild_id, ticket_options=options[:25])


def build_ticket_select_options(guild_id: int | None = None) -> list[discord.SelectOption]:
    """Constrói as SelectOptions do painel de tickets para um servidor."""
    items = get_ticket_options(guild_id) if guild_id else [dict(o) for o in DEFAULT_TICKET_OPTIONS]
    result: list[discord.SelectOption] = []
    for item in items[:25]:
        emoji = item.get("emoji") or None
        desc = item.get("description") or None
        try:
            opt = discord.SelectOption(
                label=item["label"][:100],
                value=item["value"][:100],
                emoji=emoji,
                description=desc[:100] if desc else None,
            )
        except Exception as e:
            logger.warning("Emoji inválido na opção de ticket '%s': %s", item["value"], e)
            opt = discord.SelectOption(
                label=item["label"][:100],
                value=item["value"][:100],
                description=desc[:100] if desc else None,
            )
        result.append(opt)
    return result


def slugify_ticket_value(label: str, existing_values: set[str]) -> str:
    """Gera um identificador único a partir do nome do botão."""
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "ticket"
    base = base[:80]
    candidate = base
    idx = 2
    while candidate in existing_values:
        candidate = f"{base}_{idx}"
        idx += 1
    return candidate


def get_ticket_panel_color(guild_id: int) -> int:
    """Retorna a cor configurada no painel de tickets do servidor ou a cor padrão."""
    saved = get_runtime_settings(guild_id).get("panel_color")
    return saved if isinstance(saved, int) and 0 <= saved <= 0xFFFFFF else PANEL_COLOR


async def get_ticket_panel_config(
    bot: discord.Client,
    guild_id: int,
    image_url: str | None = None,
    color: int | None = None,
) -> dict[str, object]:
    """Monta título, descrição, rodapé, cor e imagem para o painel de tickets."""
    runtime = get_runtime_settings(guild_id)
    guild = bot.get_guild(guild_id)
    team_name = guild.name if guild else "Equipe"

    tz = ZoneInfo("UTC")
    db = getattr(bot, "db", None)
    if db is not None:
        guild_data = await db.get_guild(guild_id)
        if guild_data:
            tz = ZoneInfo(guild_data.timezone)
    now = datetime.now(tz)

    panel_color = color if color is not None else get_ticket_panel_color(guild_id)
    img = image_url if image_url is not None else runtime.get("image_url")
    valid_img = img.strip() if isinstance(img, str) and img.strip() else None

    return {
        "title": f"🎫 Central de Atendimento — {team_name}",
        "description": get_panel_description(guild_id),
        "footer_text": f"Sistema de Ticket • {team_name} • {now.strftime('%d/%m/%Y %H:%M')}",
        "accent_color": panel_color,
        "image_url": valid_img,
    }
