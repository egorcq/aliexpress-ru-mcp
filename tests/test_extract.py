"""Тесты нормализации карточек выдачи."""

from __future__ import annotations

from aliexpress_ru_mcp.extract import parse_card, parse_items_total, to_int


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
