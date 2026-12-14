"""CLI de inicialização, configuração de token e atualização do PontoBot."""

from __future__ import annotations

import argparse
import getpass
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .bot import PontoBot

DEFAULT_REPO_URL = "https://github.com/Eduardo7898/PontoBot.git"


def _is_android() -> bool:
    return "TERMUX_VERSION" in os.environ or "ANDROID_ROOT" in os.environ


def _load_dotenv_into_environ(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def cmd_start() -> None:
    """Inicia o PontoBot."""
    _load_dotenv_into_environ(Path(".env"))
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token or token == "COLE_SEU_TOKEN_AQUI":
        print(
            "ERRO: Defina DISCORD_TOKEN em .env ou execute: python main.py config",
            file=sys.stderr,
        )
        sys.exit(1)

    db_path = os.environ.get("DB_PATH", "data/pontobot.db")
    bot = PontoBot(db_path=db_path)
    bot.run(token, log_handler=None)


def cmd_config() -> None:
    """Configura o DISCORD_TOKEN no arquivo .env de forma interativa."""
    token = getpass.getpass("Cole o token do PontoBot (entrada oculta): ").strip()
    if not token:
        print("❌ Nenhum token informado.", file=sys.stderr)
        sys.exit(1)

    env_path = Path(".env")
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    updated = False
    new_lines: list[str] = []
    for line in lines:
        if line.strip().startswith("DISCORD_TOKEN="):
            new_lines.append(f"DISCORD_TOKEN={token}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.insert(0, f"DISCORD_TOKEN={token}")
    if not any(ln.strip().startswith("DB_PATH=") for ln in new_lines):
        new_lines.append("DB_PATH=data/pontobot.db")
    if not any(ln.strip().startswith("SYNC_COMMANDS=") for ln in new_lines):
        new_lines.append("SYNC_COMMANDS=false")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(env_path, 0o600)
    print(f"✅ Token salvo com sucesso em {env_path.resolve()}!")


def cmd_update(repo: str = DEFAULT_REPO_URL) -> None:
    """Atualiza o PontoBot a partir do repositório GitHub."""
    print(f"🔄 Atualizando PontoBot a partir de {repo}...")
    if Path(".git").is_dir() and shutil.which("git"):
        try:
            subprocess.run(["git", "pull", "--ff-only"], check=True)
            print("✅ Repositório local atualizado via git pull!")
            return
        except subprocess.CalledProcessError:
            print("⚠️ git pull falhou. Tentando atualizar pacote via uv/pip...")

    uv_path = shutil.which("uv")
    use_uv = uv_path is not None and not _is_android()
    if use_uv and uv_path:
        try:
            subprocess.run([uv_path, "pip", "install", "--upgrade", f"git+{repo}"], check=True)
            print("✅ PontoBot atualizado com sucesso via uv!")
            return
        except subprocess.CalledProcessError:
            print("⚠️ Falha ao atualizar via uv. Tentando com pip...")

    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", f"git+{repo}"]
    try:
        subprocess.run(cmd, check=True)
        print("✅ PontoBot atualizado com sucesso via pip!")
    except subprocess.CalledProcessError as err:
        if sys.prefix == sys.base_prefix:
            subprocess.run([*cmd, "--break-system-packages"], check=True)
            print("✅ PontoBot atualizado com sucesso via pip!")
        else:
            print(f"❌ Falha ao atualizar: código {err.returncode}", file=sys.stderr)
            sys.exit(err.returncode)


def main(argv: list[str] | None = None) -> None:
    """Ponto de entrada CLI do PontoBot."""
    parser = argparse.ArgumentParser(prog="pontobot", description="CLI do PontoBot")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("start", help="Inicia o bot (padrão)")
    sub.add_parser("config", help="Configura o DISCORD_TOKEN no .env")
    up = sub.add_parser("update", help="Atualiza o PontoBot pelo GitHub")
    up.add_argument("--repo", "-r", default=DEFAULT_REPO_URL, help="URL do repositório Git")

    args = parser.parse_args(argv)
    if args.command == "config":
        cmd_config()
    elif args.command == "update":
        cmd_update(repo=args.repo)
    else:
        cmd_start()
