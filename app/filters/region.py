# -*- coding: utf-8 -*-
"""Классификация региона: ДВФО — приоритет (мягкий фильтр).

Сопоставление по подстроке без учёта регистра покрывает и «Приморский край»,
и «г. Владивосток, Приморский край", и просто «Владивосток» — для площадок,
которые отдают город вместо региона. Ничего не отбрасываем: вакансиям из ДВФО
ставится флаг приоритета, остальные попадают в общий список.
"""
from __future__ import annotations

from ..core.config import FilterConfig


def is_dvfo(region: str, cfg: FilterConfig) -> bool:
    low = (region or "").lower()
    if not low:
        return False
    for name in cfg.dvfo_regions + cfg.dvfo_cities:
        if name.lower() in low:
            return True
    return False
