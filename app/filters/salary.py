# -*- coding: utf-8 -*-
"""Нормализация зарплаты к месячному нетто-эквиваленту и проверка порога.

Правила (все параметры — в config.yaml -> salary / filters):

1. Зарплата не указана или «по договорённости» -> вакансия отбрасывается
   (filters.require_explicit_salary).
2. НДФЛ: если сумма gross (как у hh.ru) — умножаем на (1 - ndfl_rate).
3. Пересчёт периодов к месяцу:
     «в час»     × norm_hours_per_month (165)
     «за день»   × norm_workdays_per_month (21)
     «за смену»  × norm_shifts_per_month (22)
     «за вахту»  × 30 / assumed_rotation_days (допущение о длине вахты)
     «в год»     / 12
   Любой непрямой период помечает вакансию флагом needs_manual_check —
   пересчёт основан на нормативах из конфига, а не на данных работодателя.
   «За проект» пересчёту не подлежит вовсе — только флаг.
4. Вилки «от–до»: режим filters.salary_range_mode:
     min_exceeds_threshold  — строго: нижняя граница >= порога;
     max_reaches_threshold  — мягко: хотя бы верхняя граница >= порога
                              (в примечания добавляется «проверьте вилку»).
5. Валюта без курса в config.yaml -> вакансия отбраковывается с явной причиной.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ..core.config import FilterConfig, SalaryConfig
from ..models.vacancy import Vacancy
from ..utils.text import fmt_money

log = logging.getLogger("jobmonitor.filters.salary")

_MONTHLY = "monthly"


@dataclass
class SalaryVerdict:
    ok: bool
    reason: str = ""


def _net(amount: float, v: Vacancy, scfg: SalaryConfig) -> float:
    """Пересчёт gross -> net. gross is None трактуем как «на руки» (net):
    hh.ru почти всегда указывает gross, площадки без признака показывают net."""
    if v.gross is None:
        v.notes.append("признак НДФЛ не указан — считаем сумму «на руки»")
    return amount * (1.0 - scfg.ndfl_rate) if v.gross else amount


def _to_monthly(amount: float, period: str, scfg: SalaryConfig, notes: list[str]) -> tuple[float, bool]:
    """Месячный эквивалент; второй элемент — нужен ли флаг ручной проверки."""
    if period == _MONTHLY:
        return amount, False
    if period == "hourly":
        notes.append(f"пересчёт «в час» × {scfg.norm_hours_per_month} ч/мес")
        return amount * scfg.norm_hours_per_month, True
    if period == "daily":
        notes.append(f"пересчёт «за день» × {scfg.norm_workdays_per_month} дн/мес")
        return amount * scfg.norm_workdays_per_month, True
    if period == "shift":
        notes.append(f"пересчёт «за смену» × {scfg.norm_shifts_per_month} смен/мес")
        return amount * scfg.norm_shifts_per_month, True
    if period == "rotation":
        factor = 30.0 / max(scfg.assumed_rotation_days, 1)
        notes.append(
            f"пересчёт «за вахту»: вахта = {scfg.assumed_rotation_days} дн. (допущение из конфига)"
        )
        return amount * factor, True
    if period == "annual":
        notes.append("пересчёт «в год» / 12")
        return amount / 12.0, True
    # project / unknown: пересчёт невозможен
    notes.append("период оплаты «за проект»/неизвестен — требует ручной проверки")
    return amount, True


def evaluate(v: Vacancy, fcfg: FilterConfig, scfg: SalaryConfig) -> SalaryVerdict:
    """Посчитать месячный нетто-эквивалент и решить, проходит ли вакансия по зарплате."""
    notes = v.notes

    if v.salary_min is None and v.salary_max is None:
        if fcfg.require_explicit_salary:
            return SalaryVerdict(False, "зарплата не указана («по договорённости» или пусто)")
        # Флажковый режим: оставить вакансию, но явно пометить
        v.needs_manual_check = True
        notes.append("зарплата не указана — ручная проверка")
        return SalaryVerdict(True)

    currency = (v.currency or "RUR").upper()
    rate = scfg.currency_rates_rur.get(currency)
    if rate is None:
        return SalaryVerdict(
            False, f"валюта {currency} без курса в config.yaml -> salary.currency_rates_rur"
        )

    low, high = v.salary_min, v.salary_max
    if low is None and high is not None:
        # Известна только граница «до»: проверяем по ней оптимистично, помечаем
        notes.append("указана только верхняя граница («до») — ручная проверка")
        v.needs_manual_check = True
        low = high
    if high is None and low is not None:
        high = low

    if v.salary_period == "unknown":
        notes.append("период оплаты не распознан — считаем «за месяц», ручная проверка")
        v.needs_manual_check = True
        v.salary_period = _MONTHLY

    m_low, manual_low = _to_monthly(_net(low, v, scfg), v.salary_period, scfg, notes)
    m_high, manual_high = _to_monthly(_net(high, v, scfg), v.salary_period, scfg, notes)
    m_low, m_high = m_low * rate, m_high * rate

    v.salary_monthly_min = round(m_low)
    v.salary_monthly_max = round(m_high)
    if manual_low or manual_high:
        v.needs_manual_check = True

    threshold = fcfg.min_salary_monthly
    if fcfg.salary_range_mode == "min_exceeds_threshold":
        if m_low < threshold:
            return SalaryVerdict(
                False,
                f"нижняя граница {fmt_money(m_low)} ₽/мес ниже порога {fmt_money(threshold)}",
            )
        return SalaryVerdict(True)

    # max_reaches_threshold: мягкий режим
    if m_high < threshold:
        return SalaryVerdict(
            False, f"максимум {fmt_money(m_high)} ₽/мес ниже порога {fmt_money(threshold)}"
        )
    if m_low < threshold:
        notes.append("нижняя граница вилки ниже порога — проверьте условия")
    return SalaryVerdict(True)
