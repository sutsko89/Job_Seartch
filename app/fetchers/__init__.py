# -*- coding: utf-8 -*-
"""Фабрика источников по config.yaml.

hh.ru / superjob — API-источники; всё с type: "scrape" — универсальный парсер.
Отключённые в конфиге и ненастроенные (нет ключа) источники пропускаются
с пояснением в логе, не прерывая работу.
"""
from __future__ import annotations

import logging

from ..core.config import AppConfig
from ..core.http_client import HttpClient
from .base import BaseFetcher
from .hh_ru import HHRuFetcher
from .scrape import GenericScrapeFetcher
from .superjob import SuperJobFetcher

log = logging.getLogger("jobmonitor.fetchers")

_API_FETCHERS: dict[str, type[BaseFetcher]] = {
    "hh_ru": HHRuFetcher,
    "superjob": SuperJobFetcher,
}


def build_fetchers(cfg: AppConfig, http: HttpClient) -> list[BaseFetcher]:
    fetchers: list[BaseFetcher] = []
    for name, source_cfg in cfg.sources.items():
        if not source_cfg.enabled:
            log.info("Источник %s отключён в конфиге — пропускаем", name)
            continue
        cls = _API_FETCHERS.get(name) if source_cfg.type == "api" else GenericScrapeFetcher
        if cls is None:
            log.warning("Неизвестный API-источник %s — пропускаем", name)
            continue
        instance = cls(http, source_cfg, cfg)
        # SuperJob без ключа: не ошибка, а «мягкое» исключение источника
        if getattr(instance, "configured", True) is False:
            log.warning("superjob пропущен: SUPERJOB_APP_ID не задан в .env")
            continue
        fetchers.append(instance)
    return fetchers
