# -*- coding: utf-8 -*-
"""Определение формата работы: вахтовый метод + предоставление жилья.

Ищем по тексту вакансии (название + описание). Для hh.ru дополнительно
используем поле schedule.id == "shift" («Вахтовый метод») — самый надёжный
сигнал вахты, независимо от формулировок в тексте.
"""
from __future__ import annotations

import re

from ..models.vacancy import Vacancy


def detect_format(
    v: Vacancy,
    shift_pairs: list[tuple[str, re.Pattern]],
    housing_pairs: list[tuple[str, re.Pattern]],
) -> tuple[bool, bool]:
    """Вернуть (это_вахта, есть_жильё)."""
    text = " ".join(part for part in (v.title, v.description) if part).lower()

    is_vakhata = v.schedule_is_shift
    if not is_vakhata:
        for _, pattern in shift_pairs:
            if pattern.search(text):
                is_vakhata = True
                break

    housing = False
    for _, pattern in housing_pairs:
        if pattern.search(text):
            housing = True
            break
    return is_vakhata, housing
