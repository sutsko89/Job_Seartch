# -*- coding: utf-8 -*-
"""Текстовые утилиты: HTML->текст, нормализация пробелов, безопасный print."""
from __future__ import annotations

import re
import sys

_WS = re.compile(r"\s+")


def clean(text: str | None) -> str:
    """Схлопнуть все пробельные символы в один пробел и обрезать края."""
    return _WS.sub(" ", text or "").strip()


def strip_html(html: str | None) -> str:
    """Превратить HTML (описания вакансий) в читаемый текст."""
    if not html:
        return ""
    from bs4 import BeautifulSoup
    return clean(BeautifulSoup(html, "html.parser").get_text(" "))


def truncate(text: str, limit: int) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def fmt_money(value: float | None) -> str:
    """Число с пробелами-разделителями: 234900 -> '234 900'."""
    if value is None:
        return ""
    return f"{round(value):,}".replace(",", " ")


def safe_print(message: str) -> None:
    """print, безопасный для pythonw: там sys.stdout равен None,
    и обычный print привёл бы к падению."""
    if sys.stdout is None:
        return
    print(message)
