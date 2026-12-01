"""Единая модель вакансии для всех источников, фильтров, хранилища и отчёта."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass
class Vacancy:
    """Нормализованная карточка вакансии.

    Политика зарплаты:
    * salary_min / salary_max — МЕСЯЧНЫЙ эквивалент в рублях. Для hh.ru и
      SuperJob это значения API как есть (они уже месячные); пересчёт
      «в час» / «за смену» / «за вахту» выполняет filters.salary.
    * salary_raw — зарплата «как в вакансии» для отчёта (например,
      «от 1 500 руб./час»).
    * Если пересчёт невозможен, salary_min/max обнуляются, остаётся
      salary_raw и флаг manual_review — см. filters/salary.py.
    """

    source: str                       # человекочитаемое имя источника («hh.ru»)
    external_id: str                  # id вакансии в системе источника
    title: str
    company: str
    region: str                       # человекочитаемый регион («Приморский край»)
    url: str

    salary_min: float | None = None   # мес., руб. (после пересчёта)
    salary_max: float | None = None
    salary_raw: str | None = None     # как в вакансии
    currency: str = "RUB"
    salary_period: str = "month"      # month | hour | shift | vakhta
    salary_gross: bool | None = None  # True = сумма до вычета НДФЛ
    salary_converted: bool = False    # значения пересчитаны к месяцу
    salary_note: str | None = None    # пояснение пересчёта (в отчёт)

    manual_review: bool = False       # «требует ручной проверки»
    is_vakhta: bool = False           # вахтовый метод
    has_housing: bool = False         # жильё предоставляется
    dvfo: bool = False                # приоритет: Дальневосточный ФО (мягкий фильтр)

    description: str = ""             # краткий текст (snippet / duty)
    published_at: str | None = None
    matched_keyword: str | None = None  # каким ключевым словом найдена

    first_seen: str = ""              # заполняет хранилище
    last_seen: str = ""               # заполняет хранилище

    @property
    def dedup_key(self) -> str:
        """Стабильный ключ дедупликации: sha256(source + external_id | url).

        Источник входит в ключ: одинаковые id у разных площадок — разные
        вакансии. Если external_id пуст (бывает у парсеров), используется URL.
        """
        ident = self.external_id or self.url
        return hashlib.sha256(f"{self.source}|{ident}".encode("utf-8")).hexdigest()

    @property
    def salary_text(self) -> str:
        """Строка зарплаты для отчёта и уведомлений."""
        if self.salary_raw:
            base = self.salary_raw
        elif self.salary_min or self.salary_max:
            low = f"от {self.salary_min:,.0f}".replace(",", " ") if self.salary_min else ""
            high = f"до {self.salary_max:,.0f}".replace(",", " ") if self.salary_max else ""
            base = " ".join(part for part in (low, high) if part) + " руб./мес"
        else:
            base = "зарплата не указана"
        if self.salary_note:
            base += f" ({self.salary_note})"
        return base
