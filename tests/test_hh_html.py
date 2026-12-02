# -*- coding: utf-8 -*-
"""Тесты резервного HTML-канала hh.ru (апрель 2026: анонимный API закрыт, 403).

Проверяем на локальных фикстурах (без сети):
- разбор <template id="HH-Lux-InitialState"> (включая SSR-комментарии внутри JSON);
- извлечение описания из <div data-qa="vacancy-description">;
- автоматическое переключение fetcher'а на HTML-режим при 403/401 от API;
- сборку Vacancy из HTML-выдачи (compensation, area, компания, ссылка,
  признак вахты) и догрузку описания с определением периода «за вахту».
"""
from __future__ import annotations

from types import SimpleNamespace

from app.core.http_client import FetchError
from app.fetchers.hh_ru import HHRuFetcher
from app.fetchers.hh_state import extract_initial_state, extract_vacancy_description

# ----------------------------------------------------------------- фикстуры

SEARCH_HTML = """<html><body>
<template id="HH-Lux-InitialState">
{"vacancySearchResult": {"totalResults": 2,<!-- ssr-комментарий внутри JSON -->
 "vacancies": [
  {"vacancyId": 1001, "name": "Менеджер по закупкам (вахта)",
   "compensation": {"from": 250000, "to": null, "currencyCode": "RUR", "gross": true},
   "area": {"name": "Хабаровск"}, "company": {"name": "ООО Ромашка"},
   "links": {"desktop": "https://hh.ru/vacancy/1001"},
   "workFormats": [{"workFormatsElement": ["FLY_IN_FLY_OUT"]}]},
  {"vacancyId": 1002, "name": "Продавец-консультант",
   "compensation": null, "area": {"name": "Москва"},
   "company": {"visibleName": "Пятёрочка"}, "links": {}}]}}
</template>
</body></html>"""

VACANCY_HTML = """<html><body>
<template id="HH-Lux-InitialState">{}</template>
<div data-qa="vacancy-description">
  <p>Вахтовый метод, график 60/30.</p>
  <ul><li>Жильё предоставляется бесплатно</li><li>Проезд компенсируется</li></ul>
  <div>Оплата за вахту 320 000 руб.</div>
</div>
</body></html>"""

PAGE_WITHOUT_STATE = "<html><body><p>Ничего не найдено</p></body></html>"

_FORBIDDEN = FetchError(
    "GET https://api.hh.ru/vacancies не удался: "
    "403 Client Error: Forbidden for url: https://api.hh.ru/vacancies"
)


class FakeHTTP:
    """Фейковый HttpClient: API всегда падает заданной ошибкой,
    get_text отдаёт заготовленные страницы по префиксу URL."""

    def __init__(self, api_error: Exception | None = None, pages: dict[str, str] | None = None):
        self.api_calls: list[str] = []
        self.text_calls: list[str] = []
        self._api_error = api_error
        self._pages = pages or {}

    def get_json(self, url, *, params=None, headers=None):
        self.api_calls.append(url)
        if self._api_error is not None:
            raise self._api_error
        return {"items": []}

    def get_json_cached(self, url, **kwargs):
        return self.get_json(url)

    def get_text(self, url, *, params=None, headers=None):
        self.text_calls.append((url, dict(params or {})))
        for prefix, page in self._pages.items():
            if url.startswith(prefix):
                return page
        raise AssertionError(f"нет заготовленной страницы для {url}")


def _source_cfg(raw: dict) -> SimpleNamespace:
    return SimpleNamespace(name="hh_ru", base_url="https://api.hh.ru", raw=raw)


def _app_cfg() -> SimpleNamespace:
    filters = SimpleNamespace(
        profession_keywords=["менеджер по закупкам"],
        search_profession_in_description=False,
    )
    return SimpleNamespace(filters=filters, http=SimpleNamespace(cache_ttl_seconds=60))


def _fetcher(http: FakeHTTP, raw: dict | None = None) -> HHRuFetcher:
    raw = raw if raw is not None else {
        "max_pages_per_keyword": 1,
        "fetch_details_for_candidates": True,
        "area_id": 113,
        "html_fallback": True,
    }
    return HHRuFetcher(http, _source_cfg(raw), _app_cfg())


# ---------------------------------------------------------------- hh_state

def test_extract_initial_state_strips_ssr_comments():
    state = extract_initial_state(SEARCH_HTML)
    vacancies = state["vacancySearchResult"]["vacancies"]
    assert len(vacancies) == 2
    assert vacancies[0]["vacancyId"] == 1001


def test_extract_initial_state_missing_template_returns_empty_dict():
    assert extract_initial_state(PAGE_WITHOUT_STATE) == {}


def test_extract_vacancy_description_with_nested_blocks():
    text = extract_vacancy_description(VACANCY_HTML)
    assert "Вахтовый метод, график 60/30." in text
    assert "Жильё предоставляется бесплатно" in text
    assert "Проезд компенсируется" in text
    assert "Оплата за вахту 320 000 руб." in text


def test_extract_vacancy_description_absent():
    assert extract_vacancy_description(PAGE_WITHOUT_STATE) == ""


# ------------------------------------------------------- fetcher: fallback

def test_fetcher_switches_to_html_on_403():
    http = FakeHTTP(api_error=_FORBIDDEN, pages={
        "https://hh.ru/search/vacancy": SEARCH_HTML,
        "https://hh.ru/vacancy/": VACANCY_HTML,
    })
    fetcher = _fetcher(http)
    found = fetcher.fetch()

    assert http.api_calls, "сначала должна быть попытка API"
    assert any("/search/vacancy" in url for url, _ in http.text_calls)
    assert fetcher._mode == "html"

    assert len(found) == 1  # «Продавец-консультант» отсечён предфильтром профессии
    vac = found[0]
    assert vac.external_id == "1001"
    assert vac.title == "Менеджер по закупкам (вахта)"
    assert vac.company == "ООО Ромашка"
    assert vac.region == "Хабаровск"
    assert vac.url == "https://hh.ru/vacancy/1001"
    assert vac.salary_min == 250000
    assert vac.salary_max is None
    assert vac.currency == "RUR"
    assert vac.gross is True
    assert vac.schedule_is_shift is True   # FLY_IN_FLY_OUT в workFormats
    assert "Жильё предоставляется бесплатно" in vac.description
    assert vac.salary_period == "rotation"  # «за вахту» в описании


def test_fetcher_html_mode_skips_api_entirely():
    http = FakeHTTP(pages={"https://hh.ru/search/vacancy": SEARCH_HTML,
                           "https://hh.ru/vacancy/": VACANCY_HTML})
    fetcher = _fetcher(http)
    fetcher._mode = "html"
    found = fetcher.fetch()
    assert http.api_calls == []
    assert [v.external_id for v in found] == ["1001"]


def test_fallback_disabled_returns_empty():
    http = FakeHTTP(api_error=_FORBIDDEN)
    fetcher = _fetcher(http, raw={
        "max_pages_per_keyword": 1,
        "fetch_details_for_candidates": False,
        "html_fallback": False,
    })
    assert fetcher.fetch() == []
    assert http.text_calls == []


def test_search_page_without_state_yields_nothing():
    http = FakeHTTP(api_error=_FORBIDDEN, pages={"https://hh.ru/search/vacancy": PAGE_WITHOUT_STATE})
    fetcher = _fetcher(http, raw={
        "max_pages_per_keyword": 1,
        "fetch_details_for_candidates": False,
    })
    assert fetcher.fetch() == []
    assert fetcher._mode == "html"


def test_401_also_triggers_fallback():
    unauthorized = FetchError(
        "GET https://api.hh.ru/vacancies не удался: "
        "401 Client Error: Unauthorized for url: https://api.hh.ru/vacancies"
    )
    http = FakeHTTP(api_error=unauthorized, pages={"https://hh.ru/search/vacancy": SEARCH_HTML,
                                                   "https://hh.ru/vacancy/": VACANCY_HTML})
    fetcher = _fetcher(http, raw={
        "max_pages_per_keyword": 1,
        "fetch_details_for_candidates": False,
    })
    found = fetcher.fetch()
    assert fetcher._mode == "html"
    assert len(found) == 1  # детали не догружались, но вакансия собрана из выдачи


# ------------------------------------------------------ параметры страницы

def test_html_search_uses_area_and_pagination_params():
    http = FakeHTTP(api_error=_FORBIDDEN, pages={"https://hh.ru/search/vacancy": SEARCH_HTML})
    fetcher = _fetcher(http, raw={
        "max_pages_per_keyword": 2,
        "fetch_details_for_candidates": False,
        "area_id": 63,
        "html_per_page": 50,
        "search_field": "name",
    })
    fetcher._mode = "html"
    fetcher.fetch()
    # одна страница отработала, параметры ушли правильные
    assert len(http.text_calls) == 1
    url, params = http.text_calls[0]
    assert url.startswith("https://hh.ru/search/vacancy")
    assert params["area"] == 63
    assert params["per_page"] == 50
    assert params["page"] == 0
    assert params["search_field"] == "name"
