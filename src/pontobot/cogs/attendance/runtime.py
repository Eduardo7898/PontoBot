"""Configurações de runtime (canal de logs e cor) e View V2 de logs de Presença."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord

from pontobot.utils.bot_personalization import get_system_color

logger = logging.getLogger(__name__)

PRESENCE_RUNTIME_FILE = Path("data/presence_runtime.json")
_RUNTIME_CACHE: dict | None = None
_RUNTIME_CACHE_PATH: Path | None = None


def _load_all() -> dict:
    global _RUNTIME_CACHE, _RUNTIME_CACHE_PATH
    if _RUNTIME_CACHE is not None and _RUNTIME_CACHE_PATH == PRESENCE_RUNTIME_FILE:
        return _RUNTIME_CACHE
    if not PRESENCE_RUNTIME_FILE.exists():
        _RUNTIME_CACHE = {}
        _RUNTIME_CACHE_PATH = PRESENCE_RUNTIME_FILE
        return _RUNTIME_CACHE
    try:
        data = json.loads(PRESENCE_RUNTIME_FILE.read_text(encoding="utf-8"))
        _RUNTIME_CACHE = data if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning("Falha ao ler %s: %s", PRESENCE_RUNTIME_FILE, e)
        _RUNTIME_CACHE = {}
    _RUNTIME_CACHE_PATH = PRESENCE_RUNTIME_FILE
    return _RUNTIME_CACHE


def get_presence_runtime(guild_id: int) -> dict:
    bucket = _load_all().get(str(guild_id), {})
    return dict(bucket) if isinstance(bucket, dict) else {}


def save_presence_runtime(guild_id: int, **kwargs: object) -> dict:
    global _RUNTIME_CACHE, _RUNTIME_CACHE_PATH
    data = dict(_load_all())
    bucket = dict(data.get(str(guild_id), {})) if isinstance(data.get(str(guild_id)), dict) else {}
    for k, v in kwargs.items():
        if v is None:
            bucket.pop(k, None)
        else:
            bucket[k] = v
    data[str(guild_id)] = bucket
    _RUNTIME_CACHE = data
    _RUNTIME_CACHE_PATH = PRESENCE_RUNTIME_FILE
    PRESENCE_RUNTIME_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = PRESENCE_RUNTIME_FILE.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_file, PRESENCE_RUNTIME_FILE)
    return bucket


def safe_zoneinfo(tz_str: str | None) -> ZoneInfo:
    """Retorna ZoneInfo válido com fallback seguro para America/Sao_Paulo."""
    if tz_str:
        with contextlib.suppress(ZoneInfoNotFoundError, ValueError, KeyError):
            return ZoneInfo(tz_str)
    return ZoneInfo("America/Sao_Paulo")


def get_presence_panel_color(guild_id: int) -> int:
    """Retorna a cor configurada para os painéis e logs de Presença (ou cor do sistema)."""
    saved = get_presence_runtime(guild_id).get("panel_color")
    return saved if isinstance(saved, int) and 0 <= saved <= 0xFFFFFF else get_system_color()


def get_presence_log_channel_id(guild_id: int) -> int | None:
    raw = get_presence_runtime(guild_id).get("log_channel_id")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.isdigit():
        return int(raw)
    return None


def get_daily_log_message_id(guild_id: int, day_iso: str) -> int | None:
    msgs = get_presence_runtime(guild_id).get("daily_log_messages")
    if isinstance(msgs, dict):
        raw = msgs.get(day_iso)
        if isinstance(raw, int):
            return raw
        if isinstance(raw, str) and raw.isdigit():
            return int(raw)
    return None


def save_daily_log_message_id(guild_id: int, day_iso: str, message_id: int) -> None:
    rt = get_presence_runtime(guild_id)
    msgs = dict(rt.get("daily_log_messages", {})) if isinstance(rt.get("daily_log_messages"), dict) else {}
    msgs[day_iso] = message_id
    save_presence_runtime(guild_id, daily_log_messages=msgs)


def is_history_migrated(guild_id: int) -> bool:
    return bool(get_presence_runtime(guild_id).get("history_migrated", False))


def set_history_migrated(guild_id: int, value: bool = True) -> None:
    save_presence_runtime(guild_id, history_migrated=bool(value))


def parse_hex_color(raw: str | None) -> int | None:
    if raw is None:
        return None
    cleaned = raw.strip().lstrip("#")
    if cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    if len(cleaned) != 6:
        return None
    try:
        value = int(cleaned, 16)
    except ValueError:
        return None
    return value if 0 <= value <= 0xFFFFFF else None


class PresenceLogView(discord.ui.LayoutView):
    """Contêiner V2 para logs de registro e bate-ponto."""

    def __init__(
        self,
        title: str,
        description: str,
        guild_name: str,
        accent_color: int,
        *,
        unix_ts: int | None = None,
    ) -> None:
        super().__init__(timeout=None)
        ts = unix_ts if unix_ts is not None else int(time.time())
        body = f"### {title}\n{description}"
        footer = f"-# Sistema de Presença • {guild_name} • <t:{ts}:F>"
        self.add_item(
            discord.ui.Container(
                discord.ui.TextDisplay(body),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.TextDisplay(footer),
                accent_color=accent_color,
            )
        )


async def send_presence_log(
    guild: discord.Guild,
    title: str,
    description: str,
    *,
    unix_ts: int | None = None,
) -> None:
    """Envia o log em formato Container V2 ao canal de logs de Presença, se configurado."""
    log_channel_id = get_presence_log_channel_id(guild.id)
    if not log_channel_id:
        return
    channel = guild.get_channel(log_channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    view = PresenceLogView(
        title,
        description,
        guild.name,
        accent_color=get_presence_panel_color(guild.id),
        unix_ts=unix_ts,
    )
    with contextlib.suppress(discord.Forbidden, discord.HTTPException):
        await channel.send(
            view=view,
            allowed_mentions=discord.AllowedMentions(users=True),
        )
