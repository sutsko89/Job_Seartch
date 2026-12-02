# -*- coding: utf-8 -*-
"""Базовый класс источника вакансий."""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime, timezone

from ..core.config import AppConfig, SourceConfig
from ..core.http_client import HttpClient
from ..models.vacancy import Vacancy, normalize_url_for_id

log = logging.getLogger("jobmonitor.fetchers")


class BaseFetcher(ABC):
    """Один источник вакансий.

    Ошибки отдельных запросов источник обрабатывает сам (лог + пропуск);
    ошибка всего источника перехватывается в main.py — остальные
    источники продолжают работать («мягкое» падение).
    """

    name = "base"

    def __init__(self, http: HttpClient, source_cfg: SourceConfig, app_cfg: AppConfig):
        self._http = http
        self._cfg = source_cfg
        self._app = app_cfg
        # Имя источника = ключ секции в config.yaml (попадает в отчёт и ключ дедупа)
        self.name = source_cfg.name

    @abstractmethod
    def fetch(self) -> list[Vacancy]:
        """Получить и нормализовать вакансии по всем ключевым словам из конфига."""

    def _keywords(self) -> list[str]:
        """Список поисковых запросов: свой список из raw.keywords или общий
        filters.profession_keywords (по умолчанию)."""
        override = self._cfg.raw.get("keywords")
        return override or self._app.filters.profession_keywords

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _external_id_from_url(self, url: str) -> str:
        return normalize_url_for_id(url)
