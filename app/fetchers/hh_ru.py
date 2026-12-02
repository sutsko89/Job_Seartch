# -*- coding: utf-8 -*-
"""Источник hh.ru: официальный API + автоматический резервный канал (HTML).

С апреля 2026 анонимные запросы к api.hh.ru/vacancies возвращают 403 —
публичный поиск вакансий закрыт. Стратегия источника:

1) если в .env задан ``HH_API_TOKEN`` — API-запросы с ``Authorization: Bearer``
   (токен выдаётся в dev-кабинете hh после регистрации приложения);
2) иначе — и автоматически при 403/401 от API — работаем через публичную
   HTML-выдачу hh.ru (режим «html»):
   - поиск: JSON из ``<template id="HH-Lux-InitialState">`` на странице
     ``https://hh.ru/search/vacancy`` (те же параметры text/area/per_page/page);
   - детали: описание из блока ``data-qa="vacancy-description"`` на странице
     вакансии (нужно для поиска «жильё», как раньше /vacancies/{id}).

Данные те же, что видит браузер; работаем вежливо — пауза между запросами
``request_delay_seconds``, личное некоммерческое использование.
"""
from __future__ import annotations

import logging
import os
import re

from .base import BaseFetcher
from .hh_state import extract_initial_state, extract_vacancy_description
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

_SEARCH_URL = "https://hh.ru/search/vacancy"
_VACANCY_URL = "https://hh.ru/vacancy/{id}"


class HHRuFetcher(BaseFetcher):
    def __init__(self, http, source_cfg, app_cfg):
        super().__init__(http, source_cfg, app_cfg)
        # Паттерны профессии нужны и здесь — для быстрого предфильтра
        # (не тратим запросы на заведомо непрошедшие вакансии)
        self._profession = compile_patterns(app_cfg.filters.profession_keywords)
        token = os.environ.get("HH_API_TOKEN", "").strip()
        self._api_headers = {"Authorization": f"Bearer {token}"} if token else None
        self._mode = "api"                      # "api" -> при 403/401 -> "html"
        self._fallback_announced = False
        self._text_cache: dict[str, str] = {}   # HTML-страницы за один запуск

    def fetch(self) -> list[Vacancy]:
        seen_ids: set[str] = set()
        result: list[Vacancy] = []
        for keyword in self._keywords():
            result.extend(self._fetch_keyword(keyword, seen_ids))
        log.info("hh.ru: собрано %d вакансий-кандидатов (уникальных), режим=%s",
                 len(result), self._mode)
        return result

    # ------------------------------------------------------------------ API

    def _fetch_keyword(self, keyword: str, seen_ids: set[str]) -> list[Vacancy]:
        if self._mode == "html":
            return self._fetch_keyword_html(keyword, seen_ids)
        try:
            return self._fetch_keyword_api(keyword, seen_ids)
        except _ForbiddenError:
            # Публичный API закрыт (403) или токен не принят (401):
            # переключаемся на HTML-выдачу и продолжаем с этого же ключевого слова.
            if not self._html_fallback_enabled():
                log.error("hh.ru: API закрыт (403/401), fallback на HTML отключён "
                          "в конфиге (hh_ru.raw.html_fallback: false) — источник пропущен")
                return []
            self._switch_to_html()
            return self._fetch_keyword_html(keyword, seen_ids)

    def _html_fallback_enabled(self) -> bool:
        return bool(self._cfg.raw.get("html_fallback", True))

    def _switch_to_html(self) -> None:
        if self._fallback_announced:
            return
        self._fallback_announced = True
        self._mode = "html"
        if self._api_headers:
            log.info("hh.ru: API отклонил токен (403/401) — переключаюсь на HTML-выдачу hh.ru")
        else:
            log.info("hh.ru: анонимный доступ к API закрыт (403, с апреля 2026) — "
                     "переключаюсь на публичную HTML-выдачу hh.ru")

    def _fetch_keyword_api(self, keyword: str, seen_ids: set[str]) -> list[Vacancy]:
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
                data = self._http.get_json(
                    f"{self._cfg.base_url}/vacancies",
                    params=params, headers=self._api_headers,
                )
            except Exception as exc:
                if _is_forbidden(exc):
                    raise _ForbiddenError() from exc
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
        """Догрузить полное описание вакансии (нужно для поиска «жильё»). Ошибка детали не критична — работаем по сниппету."""
        try:
            data = self._http.get_json_cached(
                f"{self._cfg.base_url}/vacancies/{vacancy.external_id}",
                ttl_seconds=self._app.http.cache_ttl_seconds,
                headers=self._api_headers,
            )
        except Exception:
            log.warning("hh.ru: не удалось догрузить детали %s — работаем по сниппету", vacancy.url)
            return
        description = strip_html(data.get("description"))
        if description:
            vacancy.description = clean(f"{vacancy.description} {description}")
        self._refine_salary_period(vacancy)

    # ----------------------------------------------------------------- HTML

    def _fetch_keyword_html(self, keyword: str, seen_ids: set[str]) -> list[Vacancy]:
        max_pages = int(self._cfg.raw.get("max_pages_per_keyword", 3))
        per_page = int(self._cfg.raw.get("html_per_page", 100))
        area_id = int(self._cfg.raw.get("area_id", 113))
        found: list[Vacancy] = []

        for page in range(max_pages):
            params = {
                "text": keyword,
                "area": area_id,
                "per_page": per_page,
                "page": page,
            }
            search_field = self._cfg.raw.get("search_field")
            if search_field:
                params["search_field"] = search_field
            try:
                html = self._get_text_cached(_SEARCH_URL, params)
            except Exception:
                log.exception("hh.ru(html): ошибка запроса страницы %d для «%s»", page, keyword)
                break
            state = extract_initial_state(html)
            vsr = (state or {}).get("vacancySearchResult") or {}
            items = vsr.get("vacancies") or []
            if not items:
                break
            for item in items:
                vac_id = str(item.get("vacancyId", ""))
                if not vac_id or vac_id in seen_ids:
                    continue
                seen_ids.add(vac_id)
                vacancy = self._html_item_to_vacancy(item)
                if not self._quick_profession_match(vacancy):
                    continue
                if self._cfg.raw.get("fetch_details_for_candidates", True):
                    self._enrich_with_details_html(vacancy)
                found.append(vacancy)
            if len(items) < per_page:      # последняя страница по этому запросу
                break
        return found

    def _html_item_to_vacancy(self, item: dict) -> Vacancy:
        comp = item.get("compensation") or {}
        area = item.get("area") or {}
        company = item.get("company") or {}
        links = item.get("links") or {}
        vac_id = str(item.get("vacancyId", ""))
        return Vacancy(
            source=self.name,
            external_id=vac_id,
            title=clean(item.get("name", "")),
            company=clean(company.get("visibleName") or company.get("name") or ""),
            region=clean(area.get("name", "")),
            url=links.get("desktop") or _VACANCY_URL.format(id=vac_id),
            salary_min=comp.get("from"),
            salary_max=comp.get("to"),
            currency=comp.get("currencyCode") or "RUR",
            salary_period="monthly",
            gross=comp.get("gross"),
            description="",     # сниппета в HTML-выдаче нет — догружаем страницу вакансии
            found_at=self._now(),
            schedule_is_shift=self._shift_signal(item),
        )

    @staticmethod
    def _shift_signal(item: dict) -> bool:
        """Структурированные признаки вахты в HTML-выдаче (по аналогии
        с schedule.id == "shift" в API)."""

        schedule = item.get("workSchedule")
        if isinstance(schedule, dict):
            if schedule.get("id") == "shift" or \
                    "вахт" in str(schedule.get("name", "")).lower():
                return True
        if "FLY" in str(item.get("workFormats") or []):
            return True
        return "вахт" in str(item.get("name", "")).lower()

    def _enrich_with_details_html(self, vacancy: Vacancy) -> None:
        """Полное описание из страницы вакансии (нужно для поиска «жильё»)."""
        url = _VACANCY_URL.format(id=vacancy.external_id)
        try:
            html = self._get_text_cached(url)
        except Exception:
            log.warning("hh.ru(html): не удалось догрузить детали %s — работаем без описания",
                        vacancy.url)
            return
        description = clean(extract_vacancy_description(html))
        if description:
            vacancy.description = clean(f"{vacancy.description} {description}".strip())
        self._refine_salary_period(vacancy)

    def _get_text_cached(self, url: str, params: dict | None = None) -> str:
        """get_text с кэшем на время запуска (страницы вакансий читаются один раз,
        но повторные запуски с теми же URL не зависят от кэша HttpClient —
        кэшируем здесь, в источнике)."""
        key = f"{url}?{sorted((params or {}).items())}"
        if key not in self._text_cache:
            self._text_cache[key] = self._http.get_text(url, params=params)
        return self._text_cache[key]

    # ------------------------------------------------------------- общее

    def _refine_salary_period(self, vacancy: Vacancy) -> None:
        """Уточняем период оплаты по тексту («за вахту», «за смену» и т.п.)."""
        for pattern, period in _PERIOD_HINTS:
            if re.search(pattern, vacancy.description.lower()):
                vacancy.salary_period = period
                break

    def _quick_profession_match(self, vacancy: Vacancy) -> bool:
        text = vacancy.title
        if self._app.filters.search_profession_in_description:
            text = f"{vacancy.title} {vacancy.description}"
        return match(text, self._profession) is not None


class _ForbiddenError(RuntimeError):
    """API hh.ru закрыл доступ (403) или отклонил токен (401) — сигнал для fallback."""


def _is_forbidden(exc: Exception) -> bool:
    """403/401 в сообщении ошибки (HTTPError, обёрнутый в FetchError)."""
    return bool(re.search(r"\b40[13]\b", str(exc)))
