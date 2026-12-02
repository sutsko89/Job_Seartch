# -*- coding: utf-8 -*-
"""Источник SuperJob через официальный API (ключ из .env -> SUPERJOB_APP_ID).

Документация: https://api.superjob.ru/
Ответ поиска: {objects: [...], more: bool, total: int}. Поля объекта читаем
«защищённо» через .get() — структура может расширяться площадкой.
Если ключа нет, источник просто пропускается с предупреждением (без падения).
"""
from __future__ import annotations

import logging
import re

from .base import BaseFetcher
from ..models.vacancy import Vacancy
from ..utils.text import clean

log = logging.getLogger("jobmonitor.fetchers.superjob")

_PERIOD_HINTS: list[tuple[str, str]] = [
    (r"за\s*вахту", "rotation"),
    (r"за\s*смену", "shift"),
    (r"в\s*час", "hourly"),
    (r"за\s*день|в\s*день", "daily"),
    (r"за\s*проект", "project"),
]


class SuperJobFetcher(BaseFetcher):
    def __init__(self, http, source_cfg, app_cfg):
        super().__init__(http, source_cfg, app_cfg)
        self._app_id = app_cfg.env.get("SUPERJOB_APP_ID") or ""

    @property
    def configured(self) -> bool:
        return bool(self._app_id)

    def fetch(self) -> list[Vacancy]:
        if not self.configured:
            log.warning("superjob: SUPERJOB_APP_ID не задан в .env — источник пропущен")
            return []
        headers = {"X-Api-App-Id": self._app_id}
        seen: set[str] = set()
        result: list[Vacancy] = []
        for keyword in self._keywords():
            result.extend(self._fetch_keyword(keyword, headers, seen))
        log.info("superjob: собрано %d вакансий-кандидатов", len(result))
        return result

    def _fetch_keyword(self, keyword: str, headers: dict, seen: set[str]) -> list[Vacancy]:
        max_pages = int(self._cfg.raw.get("max_pages_per_keyword", 3))
        count = 100
        found: list[Vacancy] = []
        for page in range(max_pages):
            params = {"keywords": keyword, "count": count, "page": page}
            try:
                data = self._http.get_json(
                    f"{self._cfg.base_url}/vacancies/search/", params=params, headers=headers
                )
            except Exception:
                log.exception("superjob: ошибка запроса страницы %d для «%s»", page, keyword)
                break
            objects = data.get("objects", [])
            if not objects:
                break
            for obj in objects:
                vac_id = str(obj.get("id", ""))
                if not vac_id or vac_id in seen:
                    continue
                seen.add(vac_id)
                found.append(self._to_vacancy(obj))
            if not data.get("more"):       # площадка сама сообщает «дальше нет»
                break
        return found

    def _to_vacancy(self, obj: dict) -> Vacancy:
        description = clean(
            f"{obj.get('requirement') or ''} {obj.get('responsibility') or ''}"
        )
        vacancy = Vacancy(
            source=self.name,
            external_id=str(obj.get("id")),
            title=clean(obj.get("profession") or ""),
            company=clean(obj.get("firm_name") or ""),
            region=clean(obj.get("town") or ""),
            url=obj.get("link") or obj.get("url") or "",
            # payment_from/to == 0 означает «не указано» -> None
            salary_min=obj.get("payment_from") or None,
            salary_max=obj.get("payment_to") or None,
            currency=obj.get("currency") or "RUR",
            salary_period="monthly",
            gross=bool(self._cfg.raw.get("salary_is_gross", False)),
            description=description,
            found_at=self._now(),
        )
        for pattern, period in _PERIOD_HINTS:
            if re.search(pattern, description.lower()):
                vacancy.salary_period = period
                break
        return vacancy
