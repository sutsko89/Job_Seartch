# -*- coding: utf-8 -*-
r"""Фильтр профессии: совпадение названия вакансии с ключевыми словами
и синонимами из config.yaml.

Особенности матчинга:
- регистр не важен;
- пробелы в ключевых словах соответствуют любому числу пробельных символов;
- границы слов «(?<!\w)...(?!\w)» не дают «омтс» сработать внутри случайного слова.
"""
from __future__ import annotations

import re


def compile_patterns(keywords: list[str]) -> list[tuple[str, re.Pattern]]:
    """Компилируем один раз на весь запуск (конвейер создаёт паттерны в __init__).
    Возвращаем пары (исходное слово, регэксп) — совпавшее слово попадает в примечания."""
    pairs: list[tuple[str, re.Pattern]] = []
    for keyword in keywords:
        kw = keyword.strip().lower()
        if not kw:
            continue
        escaped = re.escape(kw).replace(r"\ ", r"\s+")
        pairs.append((kw, re.compile(rf"(?<!\w){escaped}(?!\w)")))
    return pairs


def match(text: str, pairs: list[tuple[str, re.Pattern]]) -> str | None:
    """Вернуть первое совпавшее ключевое слово (для примечаний) или None."""
    low = (text or "").lower()
    for keyword, pattern in pairs:
        if pattern.search(low):
            return keyword
    return None
