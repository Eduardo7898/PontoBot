"""Helpers do módulo de Recrutamento de Equipe (perguntas, respostas e painel via JSON)."""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import aiohttp
import discord

logger = logging.getLogger(__name__)

QUESTIONS_FILE = Path(__file__).resolve().parent / "questions.json"
DEFAULT_QUESTIONS_FILE = Path(__file__).resolve().parent / "default_questions.json"
RUNTIME_FILE = Path("data/recruitment_runtime.json")
RESPONSES_FILE = Path("data/recruitment_responses.json")
DEFAULT_PANEL_COLOR = 0xF1C40F
DEFAULT_PANEL_TEXT = (
    "Você quer fazer parte da **Equipe**?\n\n"
    "**O que buscamos:**\n"
    "🎯 Maturidade e responsabilidade\n"
    "🛡️ Conhecimento de regras e comandos de administração\n"
    "🎥 Facilidade em registrar provas (prints/vídeos)\n"
    "🤝 Boa comunicação e postura respeitosa\n\n"
    "**Como se candidatar:**\n"
    "Clique no botão abaixo e responda o formulário. Um canal exclusivo será criado para você!"
)

formularios_ativos: set[int] = set()


def parse_color_input(raw: str | None) -> int | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if cleaned.startswith("#"):
        cleaned = cleaned[1:]
    elif cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    try:
        value = int(cleaned, 16)
    except ValueError:
        return None
    return value if 0 <= value <= 0xFFFFFF else None


def load_questions() -> list[str]:
    """Lê as perguntas exclusivamente do arquivo questions.json."""
    if not QUESTIONS_FILE.exists():
        return []
    try:
        data = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("Falha ao ler %s: %s", QUESTIONS_FILE, e)
        return []
    if isinstance(data, dict) and isinstance(data.get("questions"), list):
        return [str(q) for q in data["questions"] if str(q).strip()]
    if isinstance(data, list):
        return [str(q) for q in data if str(q).strip()]
    return []


def save_questions(questions: list[str]) -> list[str]:
    """Salva a lista de perguntas no arquivo questions.json."""
    cleaned = [q.strip() for q in questions if q.strip()]
    QUESTIONS_FILE.write_text(
        json.dumps({"questions": cleaned}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return cleaned


def reset_questions_to_default() -> list[str]:
    """Restaura questions.json para o padrão original de default_questions.json."""
    if not DEFAULT_QUESTIONS_FILE.exists():
        return load_questions()
    raw = DEFAULT_QUESTIONS_FILE.read_text(encoding="utf-8")
    QUESTIONS_FILE.write_text(raw, encoding="utf-8")
    return load_questions()


def get_panel_color(guild_id: int) -> int:
    """Retorna a cor definida no painel principal de recrutamento (ou padrão)."""
    color = get_recruitment_runtime(guild_id).get("panel_color")
    return color if isinstance(color, int) and 0 <= color <= 0xFFFFFF else DEFAULT_PANEL_COLOR


def _load_json_dict(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning("Falha ao ler %s: %s", path, e)
        return {}


_RUNTIME_CACHE: dict | None = None
_RUNTIME_CACHE_PATH: Path | None = None


def _load_runtime_all() -> dict:
    global _RUNTIME_CACHE, _RUNTIME_CACHE_PATH
    if _RUNTIME_CACHE is not None and _RUNTIME_CACHE_PATH == RUNTIME_FILE:
        return _RUNTIME_CACHE
    _RUNTIME_CACHE = _load_json_dict(RUNTIME_FILE)
    _RUNTIME_CACHE_PATH = RUNTIME_FILE
    return _RUNTIME_CACHE


def get_recruitment_runtime(guild_id: int) -> dict:
    bucket = _load_runtime_all().get(str(guild_id), {})
    return dict(bucket) if isinstance(bucket, dict) else {}


def save_recruitment_runtime(guild_id: int, **kwargs: object) -> dict:
    global _RUNTIME_CACHE, _RUNTIME_CACHE_PATH
    data = dict(_load_runtime_all())
    bucket = dict(data.get(str(guild_id), {})) if isinstance(data.get(str(guild_id)), dict) else {}
    for k, v in kwargs.items():
        if v is None:
            bucket.pop(k, None)
        else:
            bucket[k] = v
    data[str(guild_id)] = bucket
    _RUNTIME_CACHE = data
    _RUNTIME_CACHE_PATH = RUNTIME_FILE
    RUNTIME_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = RUNTIME_FILE.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_file, RUNTIME_FILE)
    return bucket


def get_candidate_status_lists(guild_id: int) -> tuple[list[int], list[int]]:
    """Retorna (pendentes, reprovados) como listas de user_ids."""
    rt = get_recruitment_runtime(guild_id)
    pending = [int(x) for x in rt.get("pending_candidates", []) if isinstance(x, int) or str(x).isdigit()]
    rejected = [int(x) for x in rt.get("rejected_candidates", []) if isinstance(x, int) or str(x).isdigit()]
    return pending, rejected


def set_candidate_status(guild_id: int, user_id: int, status: str) -> None:
    """Atualiza o status do candidato ('pending', 'rejected' ou 'clear')."""
    pending, rejected = get_candidate_status_lists(guild_id)
    pending = [uid for uid in pending if uid != user_id]
    rejected = [uid for uid in rejected if uid != user_id]
    if status == "pending":
        pending.append(user_id)
    elif status == "rejected":
        rejected.append(user_id)
    save_recruitment_runtime(guild_id, pending_candidates=pending, rejected_candidates=rejected)


def clear_all_candidate_statuses(guild_id: int) -> None:
    """Limpa todos os candidatos pendentes e reprovados do servidor."""
    save_recruitment_runtime(guild_id, pending_candidates=[], rejected_candidates=[])


def is_recruitment_form_open(guild_id: int) -> bool:
    """Retorna se o formulário de recrutamento está aberto para o servidor."""
    val = get_recruitment_runtime(guild_id).get("form_open")
    return True if val is None else bool(val)


def set_recruitment_form_open(guild_id: int, aberto: bool) -> bool:
    """Abre ou fecha o formulário de recrutamento do servidor."""
    save_recruitment_runtime(guild_id, form_open=bool(aberto))
    return bool(aberto)


def save_submission_json(guild_id: int, user_id: int, username: str, qa_pairs: list[tuple[str, str]]) -> None:
    """Registra as respostas submetidas em arquivo JSON."""
    data = _load_json_dict(RESPONSES_FILE)
    guild_list = list(data.get(str(guild_id), [])) if isinstance(data.get(str(guild_id)), list) else []
    guild_list.append(
        {
            "user_id": user_id,
            "username": username,
            "submitted_at": datetime.now(UTC).isoformat(),
            "answers": [{"question": q, "answer": a} for q, a in qa_pairs],
        }
    )
    data[str(guild_id)] = guild_list[-200:]
    RESPONSES_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = RESPONSES_FILE.with_suffix(".tmp")
    tmp_file.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_file, RESPONSES_FILE)


def format_block(texto: str, limite: int = 1024) -> str:
    limpo = texto.replace("```", "`\u200b``").strip() or "[Anexo/Sem texto]"
    return f"```\n{limpo[: max(1, limite - 8)]}\n```"


_ROBLOX_SESSION: aiohttp.ClientSession | None = None


async def _get_roblox_session() -> aiohttp.ClientSession:
    global _ROBLOX_SESSION
    if _ROBLOX_SESSION is None or _ROBLOX_SESSION.closed:
        _ROBLOX_SESSION = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6))
    return _ROBLOX_SESSION


async def close_roblox_session() -> None:
    """Fecha a sessão HTTP do Roblox caso esteja aberta."""
    global _ROBLOX_SESSION
    if _ROBLOX_SESSION is not None and not _ROBLOX_SESSION.closed:
        await _ROBLOX_SESSION.close()
    _ROBLOX_SESSION = None


async def check_roblox_user(username: str) -> dict | None:
    """Verifica usuário na API do Roblox de forma assíncrona."""
    url = "https://users.roblox.com/v1/usernames/users"
    payload = {"usernames": [username], "excludeBannedUsers": False}
    try:
        session = await _get_roblox_session()
        async with session.post(url, json=payload) as resp:
            if resp.status == 200:
                data = await resp.json()
                users = data.get("data", [])
                return users[0] if users else None
    except Exception as e:
        logger.warning("Falha ao consultar API do Roblox para '%s': %s", username, e)
        return None
    return None


def extract_candidate_id(embed: discord.Embed | None) -> int | None:
    if not embed:
        return None
    textos = [embed.author.name if embed.author else ""] + [
        f.value or "" for f in embed.fields if f.name and "Usuário" in f.name
    ]
    for txt in textos:
        if m := re.search(r"\((\d{15,22})\)", txt):
            return int(m.group(1))
    return None
