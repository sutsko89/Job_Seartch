# -*- coding: utf-8 -*-
"""Генератор примера Excel-отчёта на синтетических (ДЕМО) данных.

Показывает структуру отчёта до первого реального запуска:
    python tools/make_example_report.py
Все компании и суммы вымышленные и помечены «ДЕМО».
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.models.vacancy import Vacancy  # noqa: E402
from app.report.excel_report import build_report  # noqa: E402

NOW = datetime.now(timezone.utc)


def _demo() -> list[Vacancy]:
    return [
        Vacancy(
            source="hh_ru", external_id="demo-1",
            title="Менеджер по закупкам (вахта, ДВ)", company="ООО «ДальСтрой-ДЕМО»",
            region="Владивосток", url="https://hh.ru/vacancy/0000001",
            salary_min=250000, salary_max=280000, currency="RUR", gross=False,
            description="Работа вахтовым методом 30/30. Жильё предоставляется бесплатно, "
                        "общежитие на территории объекта, проезд компенсируется.",
            found_at=NOW, schedule_is_shift=True, is_vakhata=True, housing_provided=True,
            dvfo=True, salary_monthly_min=250000, salary_monthly_max=280000, notes=[],
        ),
        Vacancy(
            source="hh_ru", external_id="demo-2",
            title="Начальник отдела снабжения (вахтовый метод)",
            company="АО «СахалинНефть-ДЕМО»", region="Южно-Сахалинск",
            url="https://hh.ru/vacancy/0000002",
            salary_min=300000, salary_max=None, currency="RUR", gross=True,
            description="Организация снабжения объектов. Вахтовый метод, предоставляется "
                        "проживание и трёхразовое питание.",
            found_at=NOW, schedule_is_shift=True, is_vakhata=True, housing_provided=True,
            dvfo=True, salary_monthly_min=261000, salary_monthly_max=261000,
            notes=["пересчёт gross->net (НДФЛ 13%)"],
        ),
        Vacancy(
            source="superjob", external_id="demo-3",
            title="Специалист по снабжению (вахта, Якутия)", company="ООО «ПолюсГео-ДЕМО»",
            region="Якутск", url="https://superjob.ru/vakansii/demo-3.html",
            salary_min=260000, salary_max=None, currency="RUR", gross=False,
            salary_period="rotation",
            description="Закупки и снабжение горнодобывающего участка. За вахту 260 000 руб. "
                        "Проживание предоставляется.",
            found_at=NOW, is_vakhata=True, housing_provided=True,
            dvfo=True, salary_monthly_min=260000, salary_monthly_max=260000,
            needs_manual_check=True,
            notes=["пересчёт «за вахту»: вахта = 30 дн. (допущение из конфига)"],
        ),
        Vacancy(
            source="hh_ru", external_id="demo-4",
            title="Менеджер по закупкам (вахта)", company="ООО «СибирьМеталл-ДЕМО»",
            region="Новосибирск", url="https://hh.ru/vacancy/0000004",
            salary_min=220000, salary_max=240000, currency="RUR", gross=False,
            description="Вахтовый метод 60/30. Предоставляется общежитие, спецодежда.",
            found_at=NOW, schedule_is_shift=True, is_vakhata=True, housing_provided=True,
            dvfo=False, salary_monthly_min=220000, salary_monthly_max=240000, notes=[],
        ),
        Vacancy(
            source="superjob", external_id="demo-5",
            title="Инженер МТО (вахта, Магадан)", company="АО «ВостокГео-ДЕМО»",
            region="Магадан", url="https://superjob.ru/vakansii/demo-5.html",
            salary_min=11000, salary_max=None, currency="RUR", gross=False,
            salary_period="shift",
            description="Материально-техническое обеспечение участка. Оплата за смену 11 000 руб. "
                        "Проживание предоставляется.",
            found_at=NOW, is_vakhata=True, housing_provided=True,
            dvfo=True, salary_monthly_min=242000, salary_monthly_max=242000,
            needs_manual_check=True,
            notes=["пересчёт «за смену" × 22 смен/мес"],
        ),
        Vacancy(
            source="hh_ru", external_id="demo-6",
            title="Специалист по закупкам и логистике", company="ООО «Приморский Порт-ДЕМО»",
            region="Приморский край, Находка", url="https://hh.ru/vacancy/0000006",
            salary_min=200000, salary_max=None, currency="RUR", gross=False,
            description="Вахтовый метод, вахта 60/60. Жильё предоставляется, оформление по ТК РФ.",
            found_at=NOW, schedule_is_shift=True, is_vakhata=True, housing_provided=True,
            dvfo=True, salary_monthly_min=200000, salary_monthly_max=200000, notes=[],
        ),
        Vacancy(
            source="superjob", external_id="demo-7",
            title="Закупщик (вахта)", company="ООО «НордЛес-ДЕМО»",
            region="Хабаровский край", url="https://superjob.ru/vakansii/demo-7.html",
            salary_min=None, salary_max=260000, currency="RUR", gross=False,
            description="Закупка материалов для лесопереработки. Вахта, общежитие предоставляется.",
            found_at=NOW, is_vakhata=True, housing_provided=True,
            dvfo=True, salary_monthly_min=260000, salary_monthly_max=260000,
            needs_manual_check=True,
            notes=["указана только верхняя граница («до") — ручная проверка"],
        ),
        Vacancy(
            source="hh_ru", external_id="demo-8",
            title="Инженер по снабжению (вахта)", company="ООО «УралЭнергоДЕМО»",
            region="Ханты-Мансийский АО", url="https://hh.ru/vacancy/0000008",
            salary_min=2000, salary_max=None, currency="RUR", gross=False,
            salary_period="hourly",
            description="Вахтовый метод. Общежитие предоставляется. Ставка 2 000 ₽ в час.",
            found_at=NOW, schedule_is_shift=True, is_vakhata=True, housing_provided=True,
            dvfo=False, salary_monthly_min=330000, salary_monthly_max=330000,
            needs_manual_check=True,
            notes=["пересчёт «в час" × 165 ч/мес"],
        ),
    ]


if __name__ == "__main__":
    demo = _demo()
    out = PROJECT_ROOT / "example_report.xlsx"
    build_report(
        demo, demo, out,
        ["Запуск: ДЕМО-данные (синтетика, не реальные вакансии)",
         "Собрано сырых вакансий: 142",
         "Прошли фильтры: 8",
         "Новых (не было в истории): 8",
         "  • hh_ru: 96 кандидатов",
         "  • superjob: 46 кандидатов"],
        by_reason={"профессия не совпала": 64,
                   "не вахта или нет упоминания жилья": 41,
                   "зарплата: нижняя граница 180 000 ₽/мес ниже порога 200 000": 12,
                   "зарплата: зарплата не указана («по договорённости" или пусто)": 17},
        min_salary=200000,
        display_timezone="Asia/Vladivostok",
    )
    print(f"Создан {out}")
