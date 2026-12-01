# -*- coding: utf-8 -*-
"""Источник hh.ru через официальный открытый API (без токена).

Документация: https://api.hh.ru/openapi
Особенности, которые учитывает код:
- поиск по названию вакансии (search_field=name), area=113 — вся Россия;
- у hh зарплата в API всегда за месяц; gross=True -> сумма до вычета НДФЛ;
- schedule.id == "shift" — «Вахтовый метод" (надёжный сигнал вахты);
- упоминания жилья обычно в полном описании, поэтому для кандидатов,
  прошедших быстрый предфильтр по названию, догружаем /vacancies/{id};
- лимит API: до 10 запросов/сек — мы работаем с паузой request_delay_seconds.
"""
from __future__ import annotations

import logging
import re

from .base import BaseFetcher
from ..filters.profession import compile_patterns, match
from ..models.vacancy import Vacancy
from ..utils.text import clean, strip_html

log = logging.getLogger("jobmonitor.fetchers.hh_ru")

# hh в API отдаёт зарплату за месяц, но текст вакансии может уточнять период
_PERIOD_HINTS: list[tuple[str, str]] = [
    (r"за\s*вахту", "rotation"),
    (r"за\s*смену", "shift"),
    (r"в\s*час", "hourly"),
    (r"за\s*день|в\s*день", "daily"),
    (r"за\s*проект", "project"),
]


class HHRuFetcher(BaseFetcher):
    def __init__(self, http, source_cfg, app_cfg):
        super().__init__(http, source_cfg, app_cfg)
        # Паттерны профессии нужны и здесь — для быстрого предфильтра
        # (не тратим запросы на заведомо непрошедшие вакансии)
        self._profession = compile_patterns(app_cfg.filters.profession_keywords)

    def fetch(self) -> list[Vacancy]:
        seen_ids: set[str] = set()
        result: list[Vacancy] = []
        for keyword in self._keywords():
            result.extend(self._fetch_keyword(keyword, seen_ids))
        log.info("hh.ru: собрано %d вакансий-кандидатов (уникальных)", len(result))
        return result

    def _fetch_keyword(self, keyword: str, seen_ids: set[str]) -> list[Vacancy]:
        max_pages = int(self._cfg.raw.get("max_pages_per_keyword", 3))
        per_page = 100
        search_field = self._cfg.raw.get("search_field", "name")
        area_id = int(self._cfg.raw.get("area_id", 113))
        found: list[Vacancy] = []

        for page in range(max_pages):
            params = {
                "text": keyword,
                "search_field": search_field,
                "area": area_id,
                "per_page": per_page,
                "page": page,
            }
            try:
                data = self._http.get_json(f"{self._cfg.base_url}/vacancies", params=params)
            except Exception:
                log.exception("hh.ru: ошибка запроса страницы %d для «%s»", page, keyword)
                break
            items = data.get("items", [])
            if not items:
                break
            for item in items:
                vac_id = str(item.get("id", ""))
                if not vac_id or vac_id in seen_ids:
                    continue
                seen_ids.add(vac_id)
                vacancy = self._to_vacancy(item)
                # Быстрый предфильтр по названию/сниппету (зеркалит правила конвейера,
                # чтобы не тратить запросы на детали заведомо чужих вакансий)
                if not self._quick_profession_match(vacancy):
                    continue
                if self._cfg.raw.get("fetch_details_for_candidates", True):
                    self._enrich_with_details(vacancy)
                found.append(vacancy)
            if len(items) < per_page:      # последняя страница по этому запросу
                break
        return found

    def _quick_profession_match(self, vacancy: Vacancy) -> bool:
        text = vacancy.title
        if self._app.filters.search_profession_in_description:
            text = f"{vacancy.title} {vacancy.description}"
        return match(text, self._profession) is not None

    def _to_vacancy(self, item: dict) -> Vacancy:
        salary = item.get("salary") or {}
        area = item.get("area") or {}
        employer = item.get("employer") or {}
        schedule = item.get("schedule") or {}
        snippet = item.get("snippet") or {}
        snippet_text = " ".join([
            clean(strip_html(snippet.get("requirement"))),
            clean(strip_html(snippet.get("responsibility"))),
        ])
        return Vacancy(
            source=self.name,
            external_id=str(item.get("id")),
            title=clean(item.get("name", "")),
            company=clean(employer.get("name", "")),
            region=clean(area.get("name", "")),
            url=item.get("alternate_url") or f"https://hh.ru/vacancy/{item.get('id')}",
            salary_min=salary.get("from"),
            salary_max=salary.get("to"),
            currency=salary.get("currency") or "RUR",
            salary_period="monthly",
            gross=salary.get("gross"),
            description=clean(snippet_text),
            found_at=self._now(),
            schedule_is_shift=(schedule.get("id") == "shift"),
        )

    def _enrich_with_details(self, vacancy: Vacancy) -> None:
        """Догрузить полное описание вакансии (нужно для поиска «жильё»).
        Ошибка детали не критична — работаем по сниппету."""
        try:
            data = self._http.get_json_cached(
                f"{self._cfg.base_url}/vacancies/{vacancy.external_id}",
                ttl_seconds=self._app.http.cache_ttl_seconds,
            )
        except Exception:
            log.warning("hh.ru: не удалось догрузить детали %s — работаем по сниппету", vacancy.url)
            return
        description = strip_html(data.get("description"))
        if description:
            vacancy.description = clean(f"{vacancy.description} {description}")
        # Уточняем период оплаты по тексту («за вахту», «за смену» и т.п.)
        for pattern, period in _PERIOD_HINTS:
            if re.search(pattern, vacancy.description.lower()):
                vacancy.salary_period = period
                break
