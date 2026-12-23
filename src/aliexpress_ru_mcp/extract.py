"""Извлечение данных из DOM aliexpress.ru и их нормализация."""

from __future__ import annotations

import re

# Текстовые узлы карточки выдачи помечены data-type="PartWrap-Text" — это самый
# устойчивый к переименованию классов признак (хешированные классы меняются).
SEARCH_JS = """
() => {
  const cards = [...document.querySelectorAll('[data-product-id]')];
  return cards.map(card => {
    const texts = [...card.querySelectorAll('[data-type="PartWrap-Text"]')]
      .map(el => (el.innerText || '').trim())
      .filter(Boolean);
    const img = card.querySelector('img');
    const link = card.querySelector('a[href]');
    return {
      id: card.getAttribute('data-product-id'),
      skuId: card.getAttribute('data-sku-id'),
      texts: texts,
      image: img ? (img.currentSrc || img.src || null) : null,
      href: link ? link.href : null,
    };
  });
}
"""

ITEM_JS = """
() => {
  const clean = el => (el && (el.innerText || '').trim()) || null;
  const uniq = arr => [...new Set(arr.filter(Boolean))];
  const texts = uniq([...document.querySelectorAll('[data-type="PartWrap-Text"]')].map(clean));
  const images = uniq([...document.querySelectorAll('img')]
    .map(img => img.currentSrc || img.src)
    .filter(src => src && src.includes('aliexpress-media')));
  return {
    title: clean(document.querySelector('h1')),
    texts: texts.slice(0, 100),
    images: images.slice(0, 30),
    bodyText: ((document.body && document.body.innerText) || '').slice(0, 8000),
  };
}
"""

DISCOUNT_RE = re.compile(r"^-\s?(\d{1,2})%$")
RATING_RE = re.compile(r"^\d(?:[.,]\d)?$")
ORDERS_RE = re.compile(r"([\d\s\u00a0]+)\s*(купили|заказов|продано|продан)", re.I)
SHIPPING_RE = re.compile(r"(дн|день|дней|бесплатн|доставк|почт)", re.I)
PRICE_VALUE_RE = re.compile(r"(\d[\d\s\u00a0]{0,12})(?:[.,]\d{1,2})?\s*(?:₽|руб)", re.I)


def price_value(text: str | None) -> int | None:
    """Достаёт сумму именно перед знаком валюты: 'до 14 дней, от 104 ₽' → 104."""
    if not text:
        return None
    match = PRICE_VALUE_RE.search(text)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(1))
    return int(digits) if digits else None


def is_shipping(text: str) -> bool:
    """Строка про доставку, а не про цену."""
    return bool(SHIPPING_RE.search(text)) or "бесплатно" in text.lower()


def to_int(value: str | None) -> int | None:
    """'1 653 ₽' → 1653. Возвращает None, если цифр нет."""
    if not value:
        return None
    digits = re.sub(r"[^\d]", "", value.split(",")[0].split(".")[0])
    return int(digits) if digits else None


def parse_card(raw: dict) -> dict:
    """Превращает текстовые узлы карточки в аккуратную запись.

    Порядок цен зависит от наличия скидки: без скидки сначала идёт текущая цена
    («1 590 ₽ с купоном») и затем зачёркнутая; со скидкой сначала зачёркнутая,
    потом процент, потом текущая («7 597 ₽ | -55% | 3 420 ₽»).
    """
    texts: list[str] = [text for text in raw.get("texts") or [] if text]
    prices: list[tuple[int, int]] = []
    discount: int | None = None
    discount_pos: int | None = None
    rating: float | None = None
    orders: int | None = None
    title: str | None = None
    shipping: str | None = None
    badges: list[str] = []

    for position, text in enumerate(texts):
        stripped = text.strip()
        # строки доставки («бесплатно», «до 14 дней, от 104 ₽») — не цена товара
        if is_shipping(stripped):
            shipping = shipping or stripped
            continue
        if "₽" in stripped or "руб" in stripped.lower():
            value = price_value(stripped)
            if value is not None:
                prices.append((position, value))
            if SHIPPING_RE.search(stripped):
                shipping = shipping or stripped
            continue
        match = DISCOUNT_RE.match(stripped)
        if match and discount_pos is None:
            discount = -int(match.group(1))
            discount_pos = position
            continue
        if RATING_RE.match(stripped) and rating is None:
            rating = float(stripped.replace(",", "."))
            continue
        match = ORDERS_RE.search(stripped)
        if match and orders is None:
            orders = to_int(match.group(1))
            continue
        if len(stripped) >= 25 and title is None:
            title = stripped
            continue
        if len(stripped) <= 24:
            badges.append(stripped)

    price: int | None = None
    price_old: int | None = None
    if discount_pos is not None:
        before = [value for position, value in prices if position < discount_pos]
        after = [value for position, value in prices if position > discount_pos]
        if after:
            price = after[0]
            price_old = before[-1] if before else None
        elif len(before) >= 2:
            # «79 ₽ | 162 ₽ | -51%»: текущая цена идёт первой, процент — в конце
            price, price_old = before[0], before[1]
        elif before:
            price = before[0]
    elif prices:
        price = prices[0][1]
        if len(prices) > 1:
            price_old = prices[1][1]

    # страховка от перепутанного порядка: «старая» цена не может быть ниже текущей
    if price is not None and price_old is not None and price_old < price:
        price, price_old = price_old, price
        if discount is not None:
            discount = round((price / price_old - 1) * 100) if price_old else None

    product_id = raw.get("id")
    sku_id = raw.get("skuId")
    url = f"https://aliexpress.ru/item/{product_id}.html"
    if sku_id:
        url += f"?sku_id={sku_id}"

    return {
        "id": product_id,
        "sku_id": sku_id,
        "title": title,
        "price": price,
        "price_old": price_old,
        "discount_percent": discount,
        "rating": rating,
        "orders": orders,
        "badges": badges,
        "shipping": shipping,
        "image": raw.get("image"),
        "url": url,
        "raw_text": " | ".join(texts),
    }


def parse_items_total(body_text: str) -> int | None:
    """«Найдено 10 000+ товаров» → 10000 (если число есть в тексте)."""
    match = re.search(r"Найдено\s+([\d\s\u00a0\u202f]+)\s*(\+?)\s*(?:товар|результат)", body_text, re.I)
    if not match:
        return None
    return to_int(match.group(1))



def parse_item(raw: dict) -> dict:
    """Карточка товара: цены, рейтинг, продавец, характеристики, фото."""
    texts: list[str] = [text for text in raw.get("texts") or [] if text]
    body: str = raw.get("bodyText") or ""

    prices = [to_int(text) for text in texts if "₽" in text]
    prices = [price for price in prices if price is not None]

    rating = None
    reviews = None
    orders = None
    seller = None

    for text in texts:
        if rating is None and RATING_RE.match(text.strip()):
            rating = float(text.strip().replace(",", "."))
        if orders is None:
            match = ORDERS_RE.search(text)
            if match:
                orders = to_int(match.group(1))

    match = re.search(r"([\d\s\u00a0]+)\s*(?:отзыв|оценк)", body, re.I)
    if match:
        reviews = to_int(match.group(1))
    match = re.search(r"Продавец[:\s]+([^\n]{2,60})", body)
    if match:
        seller = match.group(1).strip()

    specs: dict[str, str] = {}
    for line in body.splitlines():
        line = line.strip()
        if 3 < len(line) < 120 and line.count(":") == 1:
            key, value = line.split(":", 1)
            key, value = key.strip(), value.strip()
            if key and value and len(key) <= 40:
                specs.setdefault(key, value)

    return {
        "title": raw.get("title"),
        "price": prices[0] if prices else None,
        "price_old": prices[1] if len(prices) > 1 else None,
        "rating": rating,
        "reviews": reviews,
        "orders": orders,
        "seller": seller,
        "specs": dict(list(specs.items())[:40]),
        "images": raw.get("images") or [],
        "partial": True,
        "body_text": body[:4000],
    }
