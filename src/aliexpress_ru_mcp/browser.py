"""Отдельное окно Chrome для aliexpress.ru, управление через CDP.

Chrome запускается как самостоятельный процесс со своим профилем, поэтому вход,
пройденная проверка «вы не робот» и cookies сохраняются между перезапусками MCP.
Сервер подключается только к loopback-порту отладки.
"""

from __future__ import annotations

import asyncio
import ctypes
import json
import logging
import os
import random
import re
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlparse

from playwright.async_api import Browser, Page, Playwright, async_playwright

from aliexpress_ru_mcp.config import Config

ORIGIN = "https://aliexpress.ru"
ALLOWED_HOSTS = ("aliexpress.ru",)
IMAGE_HOSTS = ("aliexpress-media.com", "aliexpress.ru", "alicdn.com")

BLOCK_MARKERS = (
    "Пройдите проверку",
    "Выберите все подходящие изображения",
    "доступ ограничен",
    "punish",
)
LOGIN_MARKERS = ("Войти",)

log = logging.getLogger("aliexpress_ru_mcp")

ERROR_ALREADY_EXISTS = 183


class SingleInstance:
    """Не даёт двум процессам сервера запускать Chrome с одним профилем.

    Два Chrome на одном профиле — главная причина падений («Chrome не открыл порт
    отладки», отчёты о сбое): второй процесс ломает lock-файлы первого.
    На Windows используется именованный мьютекс, он освобождается при выходе процесса.
    """

    def __init__(self, name: str) -> None:
        self.name = name
        self._handle: int | None = None
        self._file = None

    def acquire(self) -> bool:
        if self._handle is not None or self._file is not None:
            return True
        if os.name == "nt":
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.CreateMutexW(None, False, f"Local\\{self.name}")
            if not handle:
                return False
            if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
                # мьютекс уже держит другой процесс: закрываем свой handle, чтобы не течь
                kernel32.CloseHandle(ctypes.c_void_p(handle))
                return False
            self._handle = handle
            return True
        import fcntl

        path = Path(tempfile.gettempdir()) / f"{self.name}.lock"
        self._file = open(path, "w", encoding="utf-8")  # noqa: SIM115 - живёт до release
        try:
            fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            self._file.close()
            self._file = None
            return False

    def release(self) -> None:
        if os.name == "nt":
            if self._handle:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._handle))
            self._handle = None
        elif self._file is not None:
            import fcntl

            fcntl.flock(self._file, fcntl.LOCK_UN)
            self._file.close()
            self._file = None


class AliExpressError(RuntimeError):
    """Ошибка с текстом, понятным и модели, и пользователю."""


def host_allowed(url: str, hosts: tuple[str, ...] = ALLOWED_HOSTS) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == item or host.endswith("." + item) for item in hosts)


def image_host_allowed(url: str) -> bool:
    return host_allowed(url, IMAGE_HOSTS)


def normalize_url(value: str) -> str:
    """Принимает полный адрес aliexpress.ru или путь вроде /wholesale?SearchText=..."""
    value = value.strip()
    if not value:
        raise AliExpressError("Пустой адрес")
    if value.startswith("/"):
        value = ORIGIN + value
    elif not re.match(r"^https?://", value):
        value = "https://" + value
    if not host_allowed(value):
        raise AliExpressError(
            f"Разрешён только aliexpress.ru, а не {urlparse(value).hostname or value}"
        )
    return value.replace("http://", "https://", 1)


def search_url(query: str, page: int = 1) -> str:
    url = f"{ORIGIN}/wholesale?SearchText={quote(query)}"
    if page > 1:
        url += f"&page={page}"
    return url


def item_url(product: str) -> str:
    """Ссылка на карточку по id или по полному адресу."""
    value = product.strip()
    if value.startswith("http"):
        return normalize_url(value)
    match = re.search(r"(\d{8,20})", value)
    if not match:
        raise AliExpressError("Нужен числовой id товара или полная ссылка aliexpress.ru/item/…")
    return f"{ORIGIN}/item/{match.group(1)}.html"


class AliExpressBrowser:
    """Один Chrome и одна вкладка на все вызовы инструментов."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None
        self._last_nav = 0.0
        self._last_use = time.monotonic()
        self._idle_task: asyncio.Task | None = None
        self._instance = SingleInstance(f"aliexpress-ru-mcp-{config.cdp_port}")
        self._chrome_pid: int | None = None
        self._window_minimized = False
        self.lock = asyncio.Lock()

    # --- процесс Chrome -------------------------------------------------

    def _cdp_alive(self) -> bool:
        try:
            with urllib.request.urlopen(self.config.cdp_url + "/json/version", timeout=1) as response:
                return "Browser" in json.loads(response.read())
        except Exception:  # noqa: BLE001 - порт может быть просто закрыт
            return False

    @property
    def cdp_alive(self) -> bool:
        return self._cdp_alive()

    def ensure_chrome(self) -> None:
        """Запускает Chrome, если порт отладки ещё не слушается."""
        if self._cdp_alive():
            return
        if not self._instance.acquire():
            # Chrome поднимает другой экземпляр сервера — ждём его порт, второй Chrome не плодим
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if self._cdp_alive():
                    return
                time.sleep(0.5)
            raise AliExpressError(
                "Chrome уже запускается другим экземпляром сервера. Закройте лишние процессы "
                "aliexpress_ru_mcp или повторите через минуту."
            )
        binary = self.config.chrome_binary
        if not binary.exists():
            raise AliExpressError(
                f"Chrome не найден: {binary}. Укажите путь в ALIEXPRESS_MCP_CHROME."
            )
        self.config.profile_dir.mkdir(parents=True, exist_ok=True)
        args = [
            str(binary),
            f"--user-data-dir={self.config.profile_dir}",
            f"--remote-debugging-port={self.config.cdp_port}",
            "--remote-debugging-address=127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            *self.config.chrome_args,
            ORIGIN + "/",
        ]
        if self.config.headless:
            args.insert(1, "--headless=new")
        process = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self._chrome_pid = process.pid
        deadline = time.monotonic() + 30
        while not self._cdp_alive():
            if time.monotonic() > deadline:
                raise AliExpressError(
                    "Chrome не открыл порт отладки за 30 с. Возможно, профиль уже занят "
                    "другим окном Chrome — закройте его и повторите."
                )
            time.sleep(0.5)

    async def _connect(self) -> None:
        self.ensure_chrome()
        if self._pw is None:
            self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.connect_over_cdp(self.config.cdp_url)
        if self.config.idle_seconds > 0 and (self._idle_task is None or self._idle_task.done()):
            self._idle_task = asyncio.create_task(self._idle_watch())

    async def _idle_watch(self) -> None:
        while True:
            await asyncio.sleep(min(60, max(5, self.config.idle_seconds)))
            if time.monotonic() - self._last_use < self.config.idle_seconds:
                continue
            async with self.lock:
                if time.monotonic() - self._last_use >= self.config.idle_seconds and self._cdp_alive():
                    log.info("простой %s с — закрываю Chrome", self.config.idle_seconds)
                    await self.close()
                    return

    async def close(self) -> bool:
        """Закрывает окно Chrome. Следующий вызов инструмента откроет его снова."""
        was_running = self._cdp_alive()
        if was_running:
            try:
                if self._browser is None or not self._browser.is_connected():
                    await self._connect()
                assert self._browser is not None
                session = await self._browser.new_browser_cdp_session()
                await session.send("Browser.close")
            except Exception as exc:  # noqa: BLE001 - закрытие best-effort
                log.warning("не удалось закрыть Chrome: %s", exc)
            for _ in range(40):
                if not self._cdp_alive():
                    break
                await asyncio.sleep(0.25)
        self._browser = None
        self._page = None
        self._window_minimized = False
        self._instance.release()
        return was_running

    def release_instance(self) -> None:
        """Отпускает мьютекс запуска Chrome (вызывается при завершении процесса)."""
        self._instance.release()

    # --- управление окном ------------------------------------------------

    async def _window_session(self, page: Page):
        session = await page.context.new_cdp_session(page)
        try:
            info = await session.send("Browser.getWindowForTarget")
        except Exception:
            await session.detach()
            raise
        return session, int(info["windowId"])

    def _win32_window_state(self, state: str) -> bool:
        """Резерв для Windows, если CDP не смог изменить состояние окна."""
        if os.name != "nt" or not self._chrome_pid:
            return False
        user32 = ctypes.windll.user32
        codes = {"minimized": 6, "fullscreen": 3}  # SW_MINIMIZE, SW_SHOWMAXIMIZED
        code = codes.get(state)
        if code is None:
            return False
        targets: list[int] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum(hwnd, _lparam):
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self._chrome_pid and user32.IsWindowVisible(hwnd):
                if user32.GetWindowTextLengthW(hwnd):
                    targets.append(hwnd)
            return True

        user32.EnumWindows(_enum, 0)
        for hwnd in targets:
            user32.ShowWindow(hwnd, code)
        return bool(targets)

    async def set_window_state(self, page: Page, state: str) -> bool:
        """Состояние окна: minimized | normal | maximized | fullscreen."""
        session = None
        try:
            session, window_id = await self._window_session(page)
            await session.send(
                "Browser.setWindowBounds",
                {"windowId": window_id, "bounds": {"windowState": state}},
            )
            return True
        except Exception as exc:  # noqa: BLE001 - CDP может не знать про окно
            log.debug("CDP не изменил состояние окна (%s): %s", state, exc)
            return False if self.config.headless else self._win32_window_state(state)
        finally:
            if session is not None:
                try:
                    await session.detach()
                except Exception:  # noqa: BLE001 - detach best-effort
                    pass

    async def minimize_window(self, page: Page) -> None:
        """Сворачивает окно, чтобы оно не мешало работать в других программах."""
        if self.config.headless:
            return
        if await self.set_window_state(page, "minimized"):
            self._window_minimized = True

    async def focus_for_user(self, page: Page) -> None:
        """Разворачивает окно на весь экран и выводит вперёд — для ввода капчи."""
        if self.config.headless:
            return
        await self.set_window_state(page, "fullscreen")
        self._window_minimized = False
        try:
            await page.bring_to_front()
        except Exception:  # noqa: BLE001 - фокус не критичен
            pass

    # --- вкладка и навигация --------------------------------------------

    async def page(self) -> Page:
        self._last_use = time.monotonic()
        if self._page is not None and not self._page.is_closed() and self._browser and self._browser.is_connected():
            return self._page
        if self._browser is None or not self._browser.is_connected():
            await self._connect()
        assert self._browser is not None
        context = self._browser.contexts[0] if self._browser.contexts else await self._browser.new_context()
        pages = [page for page in context.pages if not page.is_closed()]
        ours = [page for page in pages if host_allowed(page.url)]
        self._page = ours[0] if ours else (pages[0] if pages else await context.new_page())
        # окно запускается свёрнутым: работаем в фоне и не мешаем другим программам
        if not self.config.headless and not self._window_minimized:
            await self.minimize_window(self._page)
        return self._page

    async def _throttle(self) -> None:
        wait = self._last_nav + self.config.min_nav_interval + random.uniform(0, 1.0) - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_nav = time.monotonic()

    async def goto(self, url_or_path: str, settle_ms: int = 1500) -> Page:
        url = normalize_url(url_or_path)
        page = await self.page()
        await self._throttle()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as exc:  # noqa: BLE001 - сеть/таймаут
            raise AliExpressError(f"Страница не открылась: {exc}") from exc
        await self.settle(page, settle_ms)
        return page

    async def settle(self, page: Page, timeout_ms: int = 1500) -> None:
        try:
            await page.wait_for_load_state("networkidle", timeout=min(timeout_ms, 8000))
        except Exception:  # noqa: BLE001 - networkidle не всегда наступает
            pass
        await page.wait_for_timeout(300)

    async def state(self, page: Page | None = None) -> dict:
        page = page or await self.page()
        title = await page.title()
        try:
            head = await page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 2000)")
        except Exception:  # noqa: BLE001 - страница может быть в переходе
            head = ""
        blocked = "_____tmd_____" in page.url or any(marker in title or marker in head for marker in BLOCK_MARKERS)
        info = {
            "url": page.url,
            "title": title,
            "blocked": blocked,
            "logged_in": not any(marker in head for marker in LOGIN_MARKERS),
        }
        if blocked:
            info["action_needed"] = (
                "AliExpress показал проверку «вы не робот». Окно Chrome развёрнуто на весь экран — "
                "пользователю нужно пройти проверку, у него есть 5 минут: вызовите aliexpress_wait_for_user. "
                "Сами проверку не проходите."
            )
            # разворачиваем окно только когда появилась капча
            await self.focus_for_user(page)
        return info

    async def wait_until_clear(self, timeout_s: int = 300, poll_s: float = 3.0) -> dict:
        """Ждёт до 5 минут, пока человек пройдёт проверку, затем сворачивает окно обратно."""
        page = await self.page()
        await self.focus_for_user(page)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            state = await self.state(page)
            if not state["blocked"]:
                await self.minimize_window(page)
                return state
            await asyncio.sleep(poll_s)
        state = await self.state(page)
        state["timed_out"] = True
        return state
