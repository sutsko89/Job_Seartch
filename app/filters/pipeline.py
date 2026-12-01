# -*- coding: utf-8 -*-
"""Конвейер фильтров: профессия -> формат (вахта/жильё) -> зарплата -> ДВФО (мягко).

Все обязательные условия соответствуют ТЗ; ДВФО — приоритетная пометка,
а не отбраковка: непрошедшие по региону вакансии остаются в общем списке.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..core.config import FilterConfig, SalaryConfig
from ..models.vacancy import Vacancy
from .profession import compile_patterns
from .region import is_dvfo
from .salary import evaluate
from .shift_housing import detect_format

log = logging.getLogger("jobmonitor.filters")


@dataclass
class FilterStats:
    total: int = 0
    passed: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)

    def reject(self, reason: str) -> None:
        self.by_reason[reason] = self.by_reason.get(reason, 0) + 1


class FilterPipeline:
    def __init__(self, fcfg: FilterConfig, scfg: SalaryConfig):
        self.fcfg = fcfg
        self.scfg = scfg
        # Регулярные выражения компилируем один раз на запуск
        self._profession = compile_patterns(fcfg.profession_keywords)
        self._shift = compile_patterns(fcfg.shift_keywords)
        self._housing = compile_patterns(fcfg.housing_keywords)

    def run(self, vacancies: list[Vacancy]) -> tuple[list[Vacancy], FilterStats]:
        stats = FilterStats()
        passed: list[Vacancy] = []
        for v in vacancies:
            stats.total += 1
            if not self._check_profession(v):
                stats.reject("профессия не совпала")
                continue
            if not self._check_format(v):
                stats.reject("не вахта или нет упоминания жилья")
                continue
            verdict = evaluate(v, self.fcfg, self.scfg)
            if not verdict.ok:
                stats.reject(f"зарплата: {verdict.reason}")
                continue
            # ДВФО — мягкий фильтр: только пометка приоритета
            v.dvfo = is_dvfo(v.region, self.fcfg)
            passed.append(v)
            stats.passed += 1
        log.info("Фильтры: прошли %d из %d; отбраковка: %s",
                 stats.passed, stats.total, stats.by_reason or "нет")
        return passed, stats

    def _check_profession(self, v: Vacancy) -> bool:
        from .profession import match  # локальный импорт, чтобы не тянуть цикл
        text = v.title
        if self.fcfg.search_profession_in_description:
            text = f"{v.title} {v.description}"
        return match(text, self._profession) is not None

    def _check_format(self, v: Vacancy) -> bool:
        is_vakhata, has_housing = detect_format(v, self._shift, self._housing)
        v.is_vakhata = is_vakhata
        v.housing_provided = has_housing
        if self.fcfg.housing_mode == "required":
            return is_vakhata and has_housing
        return is_vakhata
