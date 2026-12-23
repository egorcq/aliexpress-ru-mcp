"""Настройки сервера из переменных окружения."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

CHROME_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
)


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser() if value else default


def _default_chrome() -> Path:
    for candidate in CHROME_CANDIDATES:
        path = Path(candidate)
        if path.exists():
            return path
    found = shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("chromium")
    return Path(found) if found else Path(CHROME_CANDIDATES[0])


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Config:
    """Рабочие пути и параметры браузера."""

    home: Path
    profile_dir: Path
    chrome_binary: Path
    cdp_port: int
    headless: bool
    min_nav_interval: float
    idle_seconds: int
    shots_dir: Path
    chrome_args: tuple[str, ...]

    @property
    def cdp_url(self) -> str:
        return f"http://127.0.0.1:{self.cdp_port}"


def load_config() -> Config:
    default_home = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "aliexpress-ru-mcp"
    home = _env_path("ALIEXPRESS_MCP_HOME", default_home)
    return Config(
        home=home,
        profile_dir=_env_path("ALIEXPRESS_MCP_PROFILE", home / "profile"),
        chrome_binary=_env_path("ALIEXPRESS_MCP_CHROME", _default_chrome()),
        cdp_port=int(os.environ.get("ALIEXPRESS_MCP_PORT", "9334")),
        # окно нужно, чтобы человек мог пройти проверку и открыть капчу-защищённые карточки
        headless=_flag("ALIEXPRESS_MCP_HEADLESS", False),
        min_nav_interval=float(os.environ.get("ALIEXPRESS_MCP_MIN_INTERVAL", "2.0")),
        idle_seconds=int(os.environ.get("ALIEXPRESS_MCP_IDLE_SECONDS", "1800")),
        shots_dir=home / "screenshots",
        chrome_args=tuple(os.environ.get("ALIEXPRESS_MCP_CHROME_ARGS", "--window-size=1280,900").split()),
    )
