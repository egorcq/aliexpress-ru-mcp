"""Тесты нормализации карточек выдачи."""

from __future__ import annotations

from aliexpress_ru_mcp.extract import parse_card, parse_items_total, price_value, to_int


def card(texts: list[str]) -> dict:
    return {"id": "1005000000000001", "skuId": "120000000000001", "texts": texts, "image": None}


def test_to_int_handles_spaces_and_coupon() -> None:
    assert to_int("1 590 ₽ с купоном") == 1590
    assert to_int("37 516") == 37516
    assert to_int("бесплатно") is None


def test_discount_card_keeps_discounted_price_current() -> None:
    data = parse_card(
        card(
            [
                "7 597 ₽",
                "-55%",
                "3 420 ₽",
                "5.0",
                "38 купили",
                "Пусковое устройство 3-в-1 для автомобиля, пиковый ток 2000 А",
                "Рекомендуем",
                "бесплатно",
            ]
        )
    )
    assert data["price"] == 3420
    assert data["price_old"] == 7597
    assert data["discount_percent"] == -55
    assert data["rating"] == 5.0
    assert data["orders"] == 38


def test_coupon_card_keeps_first_price_current() -> None:
    data = parse_card(
        card(
            [
                "1 590 ₽ с купоном",
                "3 539 ₽",
                "5.0",
                "2 622 купили",
                "Baseus магнитный внешний аккумулятор 15 Вт с кабелем USB-C",
                "бесплатно",
            ]
        )
    )
    assert data["price"] == 1590
    assert data["price_old"] == 3539
    assert data["orders"] == 2622
    assert data["url"] == "https://aliexpress.ru/item/1005000000000001.html?sku_id=120000000000001"


def test_swapped_prices_are_normalized() -> None:
    data = parse_card(
        card(
            [
                "1 000 ₽",
                "2 000 ₽",
                "4.8",
                "10 купили",
                "Очень длинное название товара для проверки эвристики",
            ]
        )
    )
    assert data["price"] == 1000
    assert data["price_old"] == 2000


def test_items_total() -> None:
    assert parse_items_total("Найдено 10 000+ товаров") == 10000
    assert parse_items_total("ничего не найдено") is None


def test_delivery_line_is_not_a_price() -> None:
    """«до 14 дней, от 104 ₽» — это доставка; раньше парсер принимал её за 14 ₽."""
    data = parse_card(
        card(
            [
                "241 ₽",
                "253 ₽",
                "-5%",
                "ESP32-DevKitC плата Wi-Fi + Bluetooth",
                "4.8",
                "7 932 купили",
                "до 14 дней, от 104 ₽",
            ]
        )
    )
    assert data["price"] == 241
    assert data["price_old"] == 253
    assert data["discount_percent"] == -5
    assert data["shipping"] == "до 14 дней, от 104 ₽"


def test_discount_at_the_end_keeps_first_price() -> None:
    """«79 ₽ | 162 ₽ | -51%»: текущая цена идёт первой, процент — последним."""
    data = parse_card(
        card(
            [
                "79 ₽",
                "162 ₽",
                "-51%",
                "Samsung 990 PRO M.2 2280 SSD 512ГБ",
                "5.0",
                "14 купили",
                "до 10 дней, бесплатно",
            ]
        )
    )
    assert data["price"] == 79
    assert data["price_old"] == 162
    assert data["discount_percent"] == -51
    assert "бесплатно" not in data["badges"]


def test_price_value_extracts_amount_before_currency() -> None:
    assert price_value("до 14 дней, от 104 ₽") == 104
    assert price_value("1 590 ₽ с купоном") == 1590
    assert price_value("4 361,65 ₽") == 4361
