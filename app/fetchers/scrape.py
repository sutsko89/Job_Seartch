# -*- coding: utf-8 -*-
"""Универсальный HTML-парсер для площадок без публичного API
(rabota.ru, avito.ru, zarplata.ru).

Принципы:
- источник включается только явно (enabled: true в config.yaml);
- перед каждым запросом проверяется robots.txt (HttpClient.can_fetch):
  запрещённые URL пропускаются, источник останавливается с записью в лог;
- селекторы карточек лежат в config.yaml -> sources.<name>.raw: правка
  верстки площадок не требует изменения кода;
- зарплата разбирается из текста карточки (utils.salary_text).
"""
from __future__ import annotations

import logging
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from .base import BaseFetcher
from ..models.vacancy import Vacancy
from ..utils.salary_text import parse_salary_text
from ..utils.text import clean

log = logging.getLogger("jobmonitor.fetchers.scrape")


class GenericScrapeFetcher(BaseFetcher):
    def fetch(self) -> list[Vacancy]:
        base = self._cfg.base_url.rstrip("/")
        if not self._http.can_fetch(base + "/"):
            log.info("%s: обход запрещён robots.txt — источник пропущен", self.name)
            return []

        template = self._cfg.raw.get("search_url_template", "")
        if not template or "{query}" not in template:
            log.warning("%s: не задан search_url_template с {query} — источник пропущен", self.name)
            return []

        max_pages = int(self._cfg.raw.get("max_pages_per_keyword", 1))
        seen: set[str] = set()
        result: list[Vacancy] = []

        for keyword in self._keywords():
            for page in range(1, max_pages + 1):
                url = template.format(query=quote(keyword), page=page)
                if not self._http.can_fetch(url):
                    break          # дальше по этому источнику идти нельзя
                try:
                    html = self._http.get_text(url)
                except Exception:
                    log.exception("%s: не удалось загрузить %s", self.name, url)
                    break
                cards = self._parse_cards(html)
                if not cards:
                    break
                for vacancy in cards:
                    if vacancy.external_id in seen:
                        continue
                    seen.add(vacancy.external_id)
                    result.append(vacancy)
        log.info("%s: собрано %d вакансий-кандидатов", self.name, len(result))
        return result

    def _parse_cards(self, html: str) -> list[Vacancy]:
        raw = self._cfg.raw
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select(raw.get("card_selector", ""))
        vacancies: list[Vacancy] = []
        for card in cards:
            title_el = card.select_one(raw.get("title_selector", "a"))
            if not title_el:
                continue
            # Ссылка: либо сам элемент заголовка <a>, либо первая ссылка в карточке
            link_el = title_el if title_el.name == "a" else card.select_one("a[href]")
            href = (link_el.get("href") if link_el else "") or ""
            url = urljoin(self._cfg.base_url, href)
            if not url:
                continue
            id_attr = raw.get("id_attr") or ""
            external_id = card.get(id_attr) or self._external_id_from_url(url)
            if not external_id:
                continue

            salary_text = self._select_text(card, raw.get("salary_selector", ""))
            parsed = parse_salary_text(salary_text) if salary_text else None

            vacancies.append(Vacancy(
                source=self.name,
                external_id=str(external_id),
                title=clean(title_el.get_text(" ")),
                company=clean(self._select_text(card, raw.get("company_selector", ""))),
                region=clean(self._select_text(card, raw.get("region_selector", ""))),
                url=url,
                salary_min=parsed[0] if parsed else None,
                salary_max=parsed[1] if parsed else None,
                salary_period=parsed[2] if parsed else "monthly",
                currency="RUR",
                gross=False,       # площадки обычно показывают суммы «на руки»
                # Текст всей карточки как «описание»: для поиска вахты/жилья его
                # хватает; конвейер обрежет до description_snippet_chars
                description=clean(card.get_text(" "))[:1200],
                found_at=self._now(),
            ))
        return vacancies

    @staticmethod
    def _select_text(card, selector: str) -> str:
        if not selector:
            return ""
        el = card.select_one(selector)
        return clean(el.get_text(" ")) if el else ""
