# -*- coding: utf-8 -*-
"""Разбор зарплаты из произвольного текста (для HTML-источников без API).

Понимает конструкции вида «от 200 000 руб.», «до 250 000 ₽», «200 000 – 300 000 руб.»,
«от 200к», а также период оплаты: «в час», «за смену», «за день», «за вахту»,
«за проект», «в месяц». Возвращает (min, max, period) или None, если чисел нет
(в т.ч. «по договорённости») — такие вакансии отбрасываются фильтром зарплаты.

Важно: подавать на вход ТОЛЬКО текст элемента зарплаты карточки,
а не всю страницу — иначе даты и прочие числа дадут шум.
"""
from __future__ import annotations

import re

from .text import clean

# Порядок важен: более специфичные периоды раньше общих
_PERIOD_PATTERNS: list[tuple[str, str]] = [
    (r"(?:руб|₽)\s*/\s*час|в\s*час|за\s*час", "hourly"),
    (r"(?:руб|₽)\s*/\s*(?:смену|смена)|за\s*смену", "shift"),
    (r"(?:руб|₽)\s*/\s*(?:вахту|вахта)|за\s*вахту|за\s*ротацию", "rotation"),
    (r"(?:руб|₽)\s*/\s*день|за\s*день|в\s*день", "daily"),
    (r"за\s*(?:проект|объект)", "project"),
    (r"в\s*(?:год|годовых)", "annual"),
    (r"(?:руб|₽)\s*/\s*мес|в\s*мес\b|в\s*месяц", "monthly"),
]

_NUMBER_RE = re.compile(r"\d[\d\u00a0 ]{0,12}")
_K_SUFFIX_RE = re.compile(r"^\s*(?:к\b|тыс\.?|k\b)")


def parse_salary_text(text: str) -> tuple[float, float | None, str] | None:
    """Вернуть (мин, макс, период) или None, если числового значения нет."""
    t = clean(text).lower()
    if not t or "договор" in t:          # «по договорённости» и т.п.
        return None

    period = "monthly"                    # умолчание: суммы считаем месячными
    for pattern, name in _PERIOD_PATTERNS:
        if re.search(pattern, t):
            period = name
            break

    numbers: list[float] = []
    for match in _NUMBER_RE.finditer(t):
        raw = match.group(0).replace("\u00a0", "").replace(" ", "")
        value = float(raw)
        # Отбрасываем «служебные» числа (даты, размеры графиков 30/60 и т.п.):
        # настоящие зарплаты либо >= 1000, либо записаны как «N к/тыс».
        suffix = t[match.end(): match.end() + 6]
        if value < 1000 and not _K_SUFFIX_RE.match(suffix):
            continue
        if _K_SUFFIX_RE.match(suffix) and value < 1000:
            value *= 1000
        numbers.append(value)

    if not numbers:
        return None
    low = numbers[0]
    high = numbers[-1] if len(numbers) > 1 and numbers[-1] != numbers[0] else None
    return (low, high, period)
