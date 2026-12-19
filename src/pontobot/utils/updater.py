"""Utilitários de atualização do PontoBot via Git/pip/uv e reinício de serviço."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_REPO_URL = "https://github.com/Eduardo7898/PontoBot.git"


def _is_android() -> bool:
    return "TERMUX_VERSION" in os.environ or "ANDROID_ROOT" in os.environ


def build_progress_bar(percent: int, width: int = 12) -> str:
    """Gera uma barra de progresso simples para embeds do Discord."""
    clamped = max(0, min(100, percent))
    filled = round((clamped / 100) * width)
    return f"[{'█' * filled}{'░' * (width - filled)}] **{clamped}%**"


async def _run_subprocess(cmd: list[str], cwd: Path) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    stdout, _ = await proc.communicate()
    output = stdout.decode("utf-8", errors="replace").strip() if stdout else ""
    return proc.returncode or 0, output


async def _pip_upgrade(repo: str, cwd: Path) -> tuple[int, str]:
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", f"git+{repo}"]
    rc, out = await _run_subprocess(cmd, cwd)
    if rc != 0 and sys.prefix == sys.base_prefix and "externally-managed-environment" in out.lower():
        return await _run_subprocess([*cmd, "--break-system-packages"], cwd)
    return rc, out


async def run_bot_update(
    on_progress: Callable[[int, str], Awaitable[None]] | None = None,
    repo: str = DEFAULT_REPO_URL,
) -> tuple[bool, str, bool]:
    """Executa a atualização do PontoBot reportando progresso."""

    async def report(percent: int, msg: str) -> None:
        if on_progress is not None:
            await on_progress(percent, msg)

    project_root = Path(__file__).resolve().parents[3]
    is_git_repo = (project_root / ".git").is_dir()

    await report(15, "Verificando atualizações e estado do repositório...")
    await asyncio.sleep(0.2)

    if is_git_repo and shutil.which("git"):
        rc, fetch_out = await _run_subprocess(["git", "fetch", "--all", "--prune"], project_root)
        if rc != 0:
            return False, f"Falha no `git fetch`:\n```{fetch_out[:600]}```", False

        await report(45, "Baixando atualizações do repositório (`git pull --ff-only`)...")
        rc, pull_out = await _run_subprocess(["git", "pull", "--ff-only"], project_root)
        if rc != 0:
            return (
                False,
                f"Não foi possível aplicar `git pull --ff-only` (verifique alterações locais):\n```{pull_out[:600]}```",
                False,
            )

        already_up_to_date = "Already up to date" in pull_out or "Já atualizado" in pull_out
        await report(80, "Sincronizando dependências do ambiente...")
        uv_path = shutil.which("uv")
        if uv_path and not _is_android() and (project_root / "pyproject.toml").is_file():
            rc_sync, sync_out = await _run_subprocess([uv_path, "sync"], project_root)
            if rc_sync != 0:
                return False, f"Falha no `uv sync`:\n```{sync_out[:600]}```", False

        await report(100, "Atualização finalizada!")
        if already_up_to_date:
            return True, "✅ O PontoBot já está na versão mais recente.", False
        return True, f"✅ Atualizado com sucesso!\n```{pull_out[:600]}```", True

    await report(45, "Atualizando pacote PontoBot via uv/pip...")
    uv_path = shutil.which("uv")
    if uv_path and not _is_android():
        rc, out = await _run_subprocess([uv_path, "pip", "install", "--upgrade", f"git+{repo}"], project_root)
        if rc != 0:
            rc, out = await _pip_upgrade(repo, project_root)
    else:
        rc, out = await _pip_upgrade(repo, project_root)

    if rc != 0:
        return False, f"Falha ao atualizar pacote:\n```{out[:600]}```", False

    await report(100, "Atualização finalizada!")
    return True, "✅ PontoBot atualizado com sucesso!", True


def schedule_service_restart(service_name: str = "pontobot.service", delay_seconds: float = 1.5) -> bool:
    """Agenda o reinício do serviço systemd do usuário se ele estiver ativo."""
    systemctl = shutil.which("systemctl")
    if not systemctl:
        return False
    try:
        res = subprocess.run(
            [systemctl, "--user", "is-active", "--quiet", service_name],
            check=False,
        )
        if res.returncode != 0:
            return False
        subprocess.Popen(
            ["sh", "-c", f"sleep {delay_seconds} && systemctl --user restart {service_name}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except Exception as e:
        logger.warning("Falha ao agendar reinício do serviço %s: %s", service_name, e)
        return False
