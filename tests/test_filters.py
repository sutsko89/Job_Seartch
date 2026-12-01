# -*- coding: utf-8 -*-
"""Тесты распознавания профессии, вахты/жилья и региона ДВФО."""
from app.core.config import FilterConfig, SalaryConfig
from app.filters.pipeline import FilterPipeline
from app.filters.profession import compile_patterns, match
from app.filters.region import is_dvfo
from app.models.vacancy import Vacancy


def make_scfg() -> SalaryConfig:
    return SalaryConfig(
        norm_workdays_per_month=21, norm_hours_per_month=165,
        norm_shifts_per_month=22, assumed_rotation_days=30,
        ndfl_rate=0.13, currency_rates_rur={"RUR": 1.0, "RUB": 1.0},
    )



def make_fcfg(**kw) -> FilterConfig:
    base = dict(
        min_salary_monthly=200000,
        require_explicit_salary=True,
        salary_range_mode="min_exceeds_threshold",
        housing_mode="required",
        search_profession_in_description=False,
        description_snippet_chars=300,
        profession_keywords=["менеджер по закупкам", "закупщик", "омтс"],
        shift_keywords=["вахта", "вахтовый"],
        housing_keywords=["жильё предоставляется", "общежитие"],
        dvfo_regions=["Приморский край", "Хабаровский край"],
        dvfo_cities=["Владивосток", "Хабаровск"],
    )
    base.update(kw)
    return FilterConfig(**base)


def test_profession_word_boundaries():
    pairs = compile_patterns(["закупщик"])
    assert match("Закупщик (вахта)", pairs) == "закупщик"
    assert match("подзакупщиково дело", pairs) is None


def test_profession_case_and_spaces():
    pairs = compile_patterns(["менеджер по закупкам"])
    assert match("МЕНЕДЖЕР  ПО  ЗАКУПКАМ", pairs) == "менеджер по закупкам"
    assert match("Менеджер по продажам", pairs) is None


def test_dvfo_region_and_city():
    fcfg = make_fcfg()
    assert is_dvfo("Владивосток", fcfg)
    assert is_dvfo("г. Хабаровск, ул. Пример", fcfg)
    assert is_dvfo("Республика Саха (Якутия)", make_fcfg(
        dvfo_regions=["Саха (Якутия)"], dvfo_cities=[]))
    assert not is_dvfo("Москва", fcfg)
    assert not is_dvfo("", fcfg)


def make_vacancy(**kw) -> Vacancy:
    base = dict(source="hh_ru", external_id="1", title="Менеджер по закупкам",
                company="ООО Тест", region="Владивосток", url="https://hh.ru/vacancy/1",
                salary_min=250000, gross=False, salary_monthly_min=250000,
                salary_monthly_max=250000)
    base.update(kw)
    return Vacancy(**base)


def test_pipeline_passes_full_match():
    pipeline = FilterPipeline(make_fcfg(), make_scfg())
    v = make_vacancy(description="Вахтовый метод. Жильё предоставляется бесплатно.")
    passed, stats = pipeline.run([v])
    assert len(passed) == 1
    assert v.is_vakhata and v.housing_provided and v.dvfo
    assert stats.by_reason == {}


def test_pipeline_rejects_without_housing():
    pipeline = FilterPipeline(make_fcfg(), make_scfg())
    v = make_vacancy(description="Вахтовый метод. Жильё не предусмотрено.")
    passed, stats = pipeline.run([v])
    assert passed == []
    assert stats.by_reason.get("не вахта или нет упоминания жилья") == 1


def test_pipeline_housing_mode_preferred():
    fcfg = make_fcfg(housing_mode="preferred")
    pipeline = FilterPipeline(fcfg, make_scfg())
    v = make_vacancy(description="Вахтовый метод 30/30, проезд компенсируется.")
    passed, _ = pipeline.run([v])
    assert len(passed) == 1
    assert v.is_vakhata and not v.housing_provided


def test_pipeline_schedule_shift_signal():
    # schedule.id == "shift" от hh.ru — вахта даже без слова в тексте
    pipeline = FilterPipeline(make_fcfg(), make_scfg())
    v = make_vacancy(schedule_is_shift=True, description="Работа на объекте. Общежитие на территории.")
    passed, _ = pipeline.run([v])
    assert len(passed) == 1


def test_pipeline_rejects_wrong_profession():
    pipeline = FilterPipeline(make_fcfg(), make_scfg())
    v = make_vacancy(title="Менеджер по продажам",
                     description="Вахта. Жильё предоставляется.")
    passed, stats = pipeline.run([v])
    assert passed == []
    assert stats.by_reason.get("профессия не совпала") == 1


def test_pipeline_region_is_soft():
    # не-ДВФО вакансия НЕ отбрасывается — только без флага приоритета
    pipeline = FilterPipeline(make_fcfg(), make_scfg())
    v = make_vacancy(region="Москва", description="Вахта. Общежитие предоставляется.")
    passed, _ = pipeline.run([v])
    assert len(passed) == 1
    assert passed[0].dvfo is False
