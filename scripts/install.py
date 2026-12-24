"""Регистрирует aliexpress-ru-mcp в Cline одной командой.

Запуск: python scripts/install.py            — прописать сервер в конфиг Cline
        python scripts/install.py --dry-run  — показать, что будет записано
        python scripts/install.py --settings <путь>  — свой файл настроек

Скрипт добавляет (или обновляет) запись "aliexpress", сохраняя остальные серверы.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = "aliexpress"


def cline_settings_paths() -> list[Path]:
    home = Path.home()
    paths = [home / ".cline" / "data" / "settings" / "cline_mcp_settings.json"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        paths.append(
            Path(appdata)
            / "Code"
            / "User"
            / "globalStorage"
            / "saoudrizwan.claude-dev"
            / "settings"
            / "cline_mcp_settings.json"
        )
    return paths


def venv_python() -> Path:
    """venv в репозитории или там, куда указал UV_PROJECT_ENVIRONMENT."""
    candidates = [ROOT / ".venv"]
    override = os.environ.get("UV_PROJECT_ENVIRONMENT")
    if override:
        candidates.append(Path(override))
    for venv in candidates:
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if python.exists():
            return python
    return candidates[0] / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def chrome_path() -> Path:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return Path(candidate)
    return Path(candidates[0])


def server_entry() -> dict:
    return {
        "command": str(venv_python()),
        "args": ["-m", "aliexpress_ru_mcp"],
        "env": {
            "ALIEXPRESS_MCP_CHROME": str(chrome_path()),
            "ALIEXPRESS_MCP_MIN_INTERVAL": "2.5",
            "ALIEXPRESS_MCP_IDLE_SECONDS": "1800",
            "ALIEXPRESS_MCP_CHROME_ARGS": "--window-size=1280,900",
        },
        "disabled": False,
        "autoApprove": [],
        "timeout": 300,
    }


def update(settings: Path, dry_run: bool) -> bool:
    if settings.exists():
        config = json.loads(settings.read_text(encoding="utf-8") or "{}")
    else:
        config = {}
    servers = config.setdefault("mcpServers", {})
    servers[SERVER] = server_entry()
    payload = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    if dry_run:
        print(f"[dry-run] {settings}")
        print(payload)
        return False
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(payload, encoding="utf-8")
    print(f"обновлён: {settings}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Регистрация aliexpress-ru-mcp в Cline")
    parser.add_argument("--dry-run", action="store_true", help="только показать конфиг")
    parser.add_argument("--settings", type=Path, help="свой путь к cline_mcp_settings.json")
    args = parser.parse_args()

    if not venv_python().exists():
        print(f"ОШИБКА: не найден venv {venv_python()}. Сначала выполните: uv sync --python 3.12")
        return 1

    if args.settings:
        update(args.settings, args.dry_run)
    else:
        updated = 0
        for path in cline_settings_paths():
            if path.exists() or path.parent.exists():
                if update(path, args.dry_run):
                    updated += 1
        if not updated and not args.dry_run:
            print("Не нашли конфиг Cline — передайте путь через --settings.")
            return 1

    print("\nГотово. Перезагрузите окно Cline (MCP Servers → обновить), чтобы сервер появился.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
