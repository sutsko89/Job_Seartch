# -*- coding: utf-8 -*-
"""Тесты фильтра зарплаты: пересчёты периодов, gross->net, вилки, порог."""
import pytest

from app.core.config import FilterConfig, SalaryConfig
from app.filters.salary import evaluate
from app.models.vacancy import Vacancy


def make_fcfg(**kw) -> FilterConfig:
    base = dict(
        min_salary_monthly=200000,
        require_explicit_salary=True,
        salary_range_mode="min_exceeds_threshold",
        housing_mode="required",
        search_profession_in_description=False,
        description_snippet_chars=300,
        profession_keywords=["закупщик"],
        shift_keywords=["вахта"],
        housing_keywords=["жильё предоставляется"],
        dvfo_regions=["Приморский край"],
        dvfo_cities=["Владивосток"],
    )
    base.update(kw)
    return FilterConfig(**base)


def make_scfg(**kw) -> SalaryConfig:
    base = dict(
        norm_workdays_per_month=21,
        norm_hours_per_month=165,
        norm_shifts_per_month=22,
        assumed_rotation_days=30,
        ndfl_rate=0.13,
        currency_rates_rur={"RUR": 1.0, "RUB": 1.0, "USD": 90.0},
    )
    base.update(kw)
    return SalaryConfig(**base)


def make_vacancy(**kw) -> Vacancy:
    base = dict(source="hh_ru", external_id="1", title="Менеджер по закупкам",
                company="ООО Тест", region="Москва", url="https://hh.ru/vacancy/1")
    base.update(kw)
    return Vacancy(**base)


def test_no_salary_rejected():
    v = make_vacancy()
    assert not evaluate(v, make_fcfg(), make_scfg()).ok


def test_monthly_gross_converted_to_net():
    # 250 000 gross -> 217 500 net >= 200 000 -> проходит
    v = make_vacancy(salary_min=250000, gross=True)
    verdict = evaluate(v, make_fcfg(), make_scfg())
    assert verdict.ok
    assert v.salary_monthly_min == 217500
    assert not v.needs_manual_check


def test_below_threshold_rejected():
    # 180 000 gross -> 156 600 net < 200 000 -> отбраковка
    v = make_vacancy(salary_min=180000, gross=True)
    verdict = evaluate(v, make_fcfg(), make_scfg())
    assert not verdict.ok
    assert "ниже порога" in verdict.reason


def test_range_strict_mode_rejects_low_bound():
    fcfg = make_fcfg(salary_range_mode="min_exceeds_threshold")
    v = make_vacancy(salary_min=150000, salary_max=260000, gross=False)
    assert not evaluate(v, fcfg, make_scfg()).ok


def test_range_soft_mode_passes_with_note():
    fcfg = make_fcfg(salary_range_mode="max_reaches_threshold")
    v = make_vacancy(salary_min=150000, salary_max=260000, gross=False)
    verdict = evaluate(v, fcfg, make_scfg())
    assert verdict.ok
    assert v.needs_manual_check is False
    assert any("вилки" in note for note in v.notes)


def test_hourly_converted_and_flagged():
    # 2 000 ₽/час * 165 ч = 330 000 -> проходит, но помечается «ручная проверка»
    v = make_vacancy(salary_min=2000, salary_period="hourly", gross=False)
    verdict = evaluate(v, make_fcfg(), make_scfg())
    assert verdict.ok
    assert v.salary_monthly_min == 330000
    assert v.needs_manual_check
    assert any("в час" in note for note in v.notes)


def test_rotation_with_assumption():
    # «за вахту" при допущении вахты 30 дней = месячная сумма
    v = make_vacancy(salary_min=250000, salary_period="rotation", gross=False)
    verdict = evaluate(v, make_fcfg(), make_scfg())
    assert verdict.ok
    assert v.salary_monthly_min == 250000
    assert v.needs_manual_check


def test_rotation_longer_than_month_rejected():
    # вахта 60 дней по 250 000 -> 125 000/мес -> ниже порога
    scfg = make_scfg(assumed_rotation_days=60)
    v = make_vacancy(salary_min=250000, salary_period="rotation", gross=False)
    assert not evaluate(v, make_fcfg(), scfg).ok


def test_only_upper_bound_flagged_but_checked():
    # указано только «до 260 000": проверка по верхней границе + флаг
    v = make_vacancy(salary_min=None, salary_max=260000, gross=False)
    verdict = evaluate(v, make_fcfg(), make_scfg())
    assert verdict.ok
    assert v.needs_manual_check


def test_unknown_currency_rejected():
    scfg = make_scfg(currency_rates_rur={"RUR": 1.0})
    v = make_vacancy(salary_min=300000, currency="TRY", gross=False)
    verdict = evaluate(v, make_fcfg(), scfg)
    assert not verdict.ok
    assert "валюта" in verdict.reason


def test_usd_converted():
    # 3 000 USD gross -> 2610 net * 90 = 234 900 -> проходит
    v = make_vacancy(salary_min=3000, currency="USD", gross=True)
    verdict = evaluate(v, make_fcfg(), make_scfg())
    assert verdict.ok
    assert v.salary_monthly_min == 234900


def test_allow_missing_salary_when_disabled():
    fcfg = make_fcfg(require_explicit_salary=False)
    v = make_vacancy()
    verdict = evaluate(v, fcfg, make_scfg())
    assert verdict.ok
    assert v.needs_manual_check


@pytest.mark.parametrize("period,multiplier", [
    ("shift", 22),
    ("daily", 21),
])
def test_period_multipliers(period, multiplier):
    v = make_vacancy(salary_min=10000, salary_period=period, gross=False)
    verdict = evaluate(v, make_fcfg(), make_scfg())
    assert verdict.ok
    assert v.salary_monthly_min == 10000 * multiplier
