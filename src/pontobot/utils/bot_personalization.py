"""Configurações persistentes de cor do sistema, status e atividade do PontoBot."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import discord

logger = logging.getLogger(__name__)

PERSONALIZATION_FILE = Path("data/bot_personalization.json")
DEFAULT_STATUS = "online"
DEFAULT_ACTIVITY_TYPE = "streaming"
DEFAULT_SYSTEM_COLOR = 0x5865F2
DEFAULT_STREAMING_URL = "https://www.twitch.tv/discord"
DEFAULT_PHRASES = [
    "⚙️ Gerenciamento servidor",
    "👥 Gerenciamento equipe",
    "📋 Reorganizando o recrutamento",
    "🛡️ Fazendo segurança {x servidores}",
    "📊 Monitorando {membros} membros",
]

STATUS_MAP: dict[str, discord.Status] = {
    "online": discord.Status.online,
    "idle": discord.Status.idle,
    "dnd": discord.Status.dnd,
    "invisible": discord.Status.invisible,
}

ACTIVITY_LABELS: dict[str, str] = {
    "streaming": "📡 Transmitindo",
    "playing": "🎮 Jogando",
    "watching": "👀 Assistindo",
    "listening": "🎧 Ouvindo",
}

STATUS_LABELS: dict[str, str] = {
    "online": "🟢 Online",
    "idle": "🌙 Ausente",
    "dnd": "⛔ Não Perturbe",
    "invisible": "⚫ Invisível",
}


_PERSONALIZATION_CACHE: dict | None = None


def _load_raw() -> dict:
    global _PERSONALIZATION_CACHE
    if _PERSONALIZATION_CACHE is not None:
        return dict(_PERSONALIZATION_CACHE)
    if not PERSONALIZATION_FILE.exists():
        _PERSONALIZATION_CACHE = {}
        return {}
    try:
        data = json.loads(PERSONALIZATION_FILE.read_text(encoding="utf-8"))
        _PERSONALIZATION_CACHE = dict(data) if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning("Falha ao ler %s: %s", PERSONALIZATION_FILE, e)
        _PERSONALIZATION_CACHE = {}
    return dict(_PERSONALIZATION_CACHE)


def _save_raw(data: dict) -> None:
    global _PERSONALIZATION_CACHE
    _PERSONALIZATION_CACHE = dict(data)
    PERSONALIZATION_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = PERSONALIZATION_FILE.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_file, PERSONALIZATION_FILE)


def get_system_color() -> int:
    raw = _load_raw().get("system_color")
    return raw if isinstance(raw, int) and 0 <= raw <= 0xFFFFFF else DEFAULT_SYSTEM_COLOR


def save_system_color(color: int) -> int:
    data = _load_raw()
    data["system_color"] = color
    _save_raw(data)
    return color


def get_presence_settings() -> dict:
    raw = _load_raw()
    status_type = str(raw.get("status_type") or DEFAULT_STATUS)
    if status_type not in STATUS_MAP:
        status_type = DEFAULT_STATUS
    activity_type = str(raw.get("activity_type") or DEFAULT_ACTIVITY_TYPE)
    if activity_type not in ACTIVITY_LABELS:
        activity_type = DEFAULT_ACTIVITY_TYPE
    raw_phrases = raw.get("phrases")
    phrases = [str(p).strip() for p in raw_phrases if str(p).strip()] if isinstance(raw_phrases, list) else []
    if not phrases:
        phrases = list(DEFAULT_PHRASES)
    return {"status_type": status_type, "activity_type": activity_type, "phrases": phrases[:20]}


def save_presence_settings(
    *,
    status_type: str | None = None,
    activity_type: str | None = None,
    phrases: list[str] | None = None,
) -> dict:
    current = get_presence_settings()
    data = _load_raw()
    if status_type in STATUS_MAP:
        current["status_type"] = status_type
    if activity_type in ACTIVITY_LABELS:
        current["activity_type"] = activity_type
    if phrases is not None:
        cleaned = [p.strip()[:128] for p in phrases if p.strip()][:20]
        if cleaned:
            current["phrases"] = cleaned
    data.update(current)
    _save_raw(data)
    return current


def reset_presence_settings() -> dict:
    data = _load_raw()
    for key in ("status_type", "activity_type", "phrases"):
        data.pop(key, None)
    _save_raw(data)
    return get_presence_settings()


def build_discord_activity(activity_type: str, text: str) -> discord.BaseActivity:
    if activity_type == "playing":
        return discord.Game(name=text)
    if activity_type == "watching":
        return discord.Activity(type=discord.ActivityType.watching, name=text)
    if activity_type == "listening":
        return discord.Activity(type=discord.ActivityType.listening, name=text)
    return discord.Streaming(name=text, url=DEFAULT_STREAMING_URL)
