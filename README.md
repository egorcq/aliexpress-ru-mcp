# aliexpress-ru-mcp

MCP-сервер для **aliexpress.ru**: поиск товаров и чтение карточек через отдельное окно
Google Chrome (CDP). Ключи API не нужны, ничего не покупает — только читает.

> Неофициальный проект, с AliExpress не связан. Используйте для своего аккаунта и в
> рамках правил сайта: разумные объёмы запросов, без обхода капчи.

**English summary.** MCP server for the Russian AliExpress storefront (`aliexpress.ru`).
Product search and product pages are read from a dedicated Chrome window over CDP — no API
keys, read-only. Search works out of the box; product pages are anti-bot protected more
strictly and open after the human passes a check once (cookies persist in the profile).

## Зачем свой сервер

Готовые MCP-серверы для AliExpress работают с `aliexpress.com` и парсят его разметку.
Из России `aliexpress.com` редиректит на `aliexpress.ru` и отдаёт антибот-страницу
(`_____tmd_____/punish`), поэтому они не работают. Здесь используется нативный
`aliexpress.ru`: выдача отдаётся обычной SSR-страницей, карточки — после рендеринга.

## Инструменты

| Инструмент | Что делает |
|---|---|
| `aliexpress_status` | запускает Chrome при необходимости, возвращает url, title, `blocked`, `logged_in` |
| `search_products` | выдача: id, название, цена, старая цена, скидка, рейтинг, число покупок, бейджи, доставка, фото, ссылка. Фильтры `min_price`/`max_price`, сортировка `price_asc`/`price_desc`/`orders`/`rating` |
| `get_product` | карточка по id или ссылке: цена, рейтинг, отзывы, продавец, характеристики, фото |
| `aliexpress_open` | открыть любую страницу aliexpress.ru |
| `aliexpress_read` | видимый текст страницы частями (`selector`, `offset`, `max_chars`) |
| `aliexpress_wait_for_user` | выводит окно Chrome и ждёт, пока человек пройдёт проверку |
| `aliexpress_save_images` | скачивает фото с `aliexpress-media.com` в папку |
| `aliexpress_close_browser` | закрывает окно, следующий вызов откроет снова |

## Установка одной командой

Полная установка «с нуля» — четыре строки, дальше сервер сам появится в Cline:

```powershell
git clone https://github.com/egorcq/aliexpress-ru-mcp.git
cd aliexpress-ru-mcp
uv sync --python 3.12          # создаёт .venv и ставит зависимости
python scripts\install.py      # прописывает сервер "aliexpress" в Cline (--dry-run — только показать)
```

`install.py` находит конфиг Cline (`%USERPROFILE%\.cline\data\settings\cline_mcp_settings.json`,
резерв — VS Code-расширение), добавляет запись `aliexpress` с путём к Chrome и **не трогает остальные
серверы**. После этого перезагрузите окно Cline (MCP Servers → обновить).

Проверка: `uv run pytest -q` — 8 тестов парсера.

### Если вам дали ссылку на этот репозиторий (инструкция для AI-агента)

1. `git clone https://github.com/egorcq/aliexpress-ru-mcp.git` и перейти в каталог.
2. `uv sync --python 3.12`.
3. `python scripts\install.py` (Windows) или `python scripts/install.py` (macOS/Linux).
4. Попросить пользователя перезагрузить окно Cline.
5. Вызвать `aliexpress_status` — сервер должен открыть Chrome **свёрнутым** и вернуть `url`, `title`, `blocked`.

Ничего больше настраивать не нужно: ключи API не требуются, профиль Chrome, пути и переменные
окружения установщик прописывает сам.

## Требования

- Python **3.12+** и [uv](https://docs.astral.sh/uv/);
- установленный Google Chrome (браузеры Playwright не скачиваются);
- проверено на Windows 11 + Chrome 159, Python 3.12.15.

## Подключение к Cline

`%USERPROFILE%\.cline\data\settings\cline_mcp_settings.json`:

```json
{
  "mcpServers": {
    "aliexpress": {
      "command": "C:\\Users\\<user>\\AppData\\Local\\aliexpress-ru-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "aliexpress_ru_mcp"],
      "env": {
        "ALIEXPRESS_MCP_CHROME": "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
        "ALIEXPRESS_MCP_MIN_INTERVAL": "2.5",
        "ALIEXPRESS_MCP_IDLE_SECONDS": "1800",
        "ALIEXPRESS_MCP_CHROME_ARGS": "--window-size=1280,900"
      },
      "disabled": false,
      "autoApprove": [],
      "timeout": 300
    }
  }
}
```

## Настройки

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `ALIEXPRESS_MCP_HOME` | `%LOCALAPPDATA%\aliexpress-ru-mcp` | рабочая папка (профиль, скриншоты) |
| `ALIEXPRESS_MCP_PROFILE` | `<home>\profile` | профиль Chrome (cookies, вход) |
| `ALIEXPRESS_MCP_CHROME` | первый найденный Chrome | путь к chrome.exe |
| `ALIEXPRESS_MCP_PORT` | `9334` | порт CDP (только loopback) |
| `ALIEXPRESS_MCP_HEADLESS` | `0` | `1` — без окна (карточки тогда почти всегда под проверкой) |
| `ALIEXPRESS_MCP_MIN_INTERVAL` | `2.0` | пауза между переходами, секунды |
| `ALIEXPRESS_MCP_IDLE_SECONDS` | `1800` | закрыть Chrome после простоя |
| `ALIEXPRESS_MCP_CHROME_ARGS` | `--window-size=1280,900` | флаги Chrome |

## Ограничения (важно)

- **Карточки товаров** защищены антиботом жёстче выдачи: при `get_product` часто
  приходит `blocked: true`. Это не ошибка сервера: нужно один раз пройти проверку
  в окне Chrome (кнопка «Проверка» — выбор изображений), после чего cookies
  сохраняются в профиле и карточки открываются.
- **Выдача** работает без проверки, но при частых запросах Алиэкспресс может
  показать проверку и на ней. Правило: пауза между запросами, не больше пары
  страниц подряд, при `blocked` — `aliexpress_wait_for_user`, а не повтор.
- Разметка `aliexpress.ru` — React с хешированными классами. Парсер опирается на
  устойчивые атрибуты `data-product-id`, `data-sku-id`, `data-type="PartWrap-Text"`.
  Если Алиэкспресс их поменяет, править `extract.py` — тесты покажут, что сломалось.
- Сервер читает только `aliexpress.ru`; картинки — `aliexpress-media.com`, `alicdn.com`.

## Как это устроено

```text
LLM-клиент (Cline, Claude Desktop, Cursor…)
      │  MCP по stdio
      ▼
aliexpress-ru-mcp (Python, FastMCP + Playwright)
  ├─ browser.py  — запуск Chrome со своим профилем, подключение по CDP 127.0.0.1:9334,
  │                паузы между переходами, детектор проверки, ожидание человека
  ├─ extract.py  — JS-извлечение карточек и карточки товара + нормализация цен/рейтингов
  └─ server.py   — 8 инструментов MCP
      │  CDP только на loopback
      ▼
Google Chrome (профиль %LOCALAPPDATA%\aliexpress-ru-mcp\profile) ← проверку проходит человек
      │
      ▼
aliexpress.ru
```

Chrome живёт отдельно от сервера: окно, вход и пройденная проверка переживают
перезапуск MCP-клиента. Через `ALIEXPRESS_MCP_IDLE_SECONDS` окно закрывается после
простоя, а следующий вызов открывает его снова.

**Поведение окна (не мешает работе):**

- Chrome запускается **свёрнутым** — в панели задач, но не поверх других программ;
- если сайт показал проверку «вы не робот», окно **разворачивается на весь экран** и выводится вперёд;
- `aliexpress_wait_for_user` даёт человеку **5 минут** (300 с) на ввод капчи;
- после прохождения проверки окно **автоматически сворачивается** обратно.

Состояние окна меняется через CDP (`Browser.setWindowBounds`), резерв для Windows — Win32
`ShowWindow`. При `ALIEXPRESS_MCP_HEADLESS=1` окно не создаётся вовсе (но капчу пройти нельзя).

Запуск Chrome защищён мьютексом (`SingleInstance`): если окно уже поднимает другой
экземпляр сервера, второй Chrome с тем же профилем не стартует — именно это ломало
lock-файлы профиля и приводило к падениям браузера. При выходе клиента сервер
закрывает Chrome и освобождает мьютекс.

## Лицензия

[MIT](LICENSE) © 2026 egorcq

