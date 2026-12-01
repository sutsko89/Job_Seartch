"""Текстовые утилиты: нормализация, очистка HTML, поиск ключевых слов."""
from __future__ import annotations

import html
import re

_WS_RE = re.compile(r"\s+")
_TAG_RE = re.compile(r"<[^>]+>")


def normalize_text(text: str | None) -> str:
    """Нижний регистр, «ё» -> «е», свёрнутые пробелы.

    Основание для всех текстовых сравнений: конфиг можно писать в
    человеческом виде, а сопоставление всё равно регистронезависимое.
    """
    return _WS_RE.sub(" ", (text or "").lower().replace("ё", "е")).strip()


def strip_html(text: str | None) -> str:
    """Убирает HTML-теги и сущности (без зависимости от BeautifulSoup)."""
    if not text:
        return ""
    plain = html.unescape(_TAG_RE.sub(" ", text))
    return _WS_RE.sub(" ", plain).strip()


def contains_keyword(normalized_text: str, keyword: str) -> bool:
    """Ищет ключевое слово как подстроку в нормализованном тексте."""
    needle = normalize_text(keyword)
    return bool(needle) and needle in normalized_text


def find_keywords(normalized_text: str, keywords: list[str]) -> str | None:
    """Возвращает самое длинное найденное ключевое слово (или None).

    «Самое длинное» — чтобы в лог/отчёт попало более конкретное совпадение,
    например «начальник отдела снабжения», а не просто «снабженец».
    """
    best: str | None = None
    for keyword in keywords:
        needle = normalize_text(keyword)
        if needle and needle in normalized_text:
            if best is None or len(needle) > len(normalize_text(best)):
                best = keyword
    return best


def money(amount: float | int | None) -> str:
    """200000 -> '200 000'."""
    if amount is None:
        return ""
    return f"{int(amount):,}".replace(",", " ")


def trim(text: str | None, limit: int = 300) -> str:
    """Обрезает длинный текст с многоточием (для колонки описания в Excel)."""
    clean = _WS_RE.sub(" ", (text or "")).strip()
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def excerpt_around(normalized_text: str, needle: str, window: int = 240) -> str:
    """Фрагмент текста вокруг найденного ключевого слова — для описания в отчёте."""
    idx = normalized_text.find(needle)
    if idx < 0:
        return normalized_text[:window]
    start = max(0, idx - window // 2)
    end = min(len(normalized_text), idx + len(needle) + window // 2)
    return ("…" if start > 0 else "") + normalized_text[start:end] + ("…" if end < len(normalized_text) else "")
