# -*- coding: utf-8 -*-
"""HTTP-клиент: сессия, retry с экспоненциальной задержкой, rate limiting,
кэш ответов в памяти и проверка robots.txt (для HTML-источников).

Единая точка сетевого доступа — удобно ограничивать и отлаживать.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.robotparser
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import HttpConfig

log = logging.getLogger("jobmonitor.http")


class FetchError(RuntimeError):
    """Сетевая ошибка конкретного запроса. Источник перехватывает её
    сам и «мягко» падает, не останавливая остальные источники."""


class HttpClient:
    def __init__(self, cfg: HttpConfig):
        self._cfg = cfg
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": self._latin1_safe(cfg.user_agent)})
        retry = Retry(
            total=cfg.max_retries,
            backoff_factor=cfg.retry_backoff_seconds,   # паузы: 0, backoff, 2*backoff, 4*backoff...
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)
        self._last_request_at = 0.0
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._json_cache: dict[str, tuple[datetime, Any]] = {}

    @staticmethod
    def _latin1_safe(value: str) -> str:
        """Значения HTTP-заголовков кодируются в latin-1 (RFC 7230).

        Кириллица в user_agent (config.yaml) или в пользовательских заголовках
        вызывала UnicodeEncodeError ещё до отправки запроса. Здесь мы бережно
        заменяем такие символы, чтобы источник не падал целиком.
        """
        try:
            value.encode("latin-1")
            return value
        except UnicodeEncodeError:
            safe = value.encode("latin-1", errors="replace").decode("latin-1")
            log.warning(
                "Значение HTTP-заголовка содержит символы вне latin-1 и заменено: %r -> %r",
                value, safe,
            )
            return safe

    # -------------------------------------------------------------- базовые

    def _throttle(self) -> None:
        """Минимальная пауза между запросами — уважение к лимитам площадок."""
        wait = self._cfg.request_delay_seconds - (time.monotonic() - self._last_request_at)
        if wait > 0:
            time.sleep(wait)
        self._last_request_at = time.monotonic()

    def get(self, url: str, *, params: dict | None = None,
            headers: dict | None = None) -> requests.Response:
        self._throttle()
        safe_headers = (
            {k: self._latin1_safe(str(v)) for k, v in headers.items()}
            if headers else None
        )
        try:
            resp = self._session.get(
                url, params=params, headers=safe_headers,
                timeout=self._cfg.timeout_seconds
            )
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            raise FetchError(f"GET {url} не удался: {exc}") from exc

    def get_json(self, url: str, *, params: dict | None = None,
                 headers: dict | None = None) -> Any:
        return self.get(url, params=params, headers=headers).json()

    def get_text(self, url: str, *, params: dict | None = None,
                 headers: dict | None = None) -> str:
        return self.get(url, params=params, headers=headers).text

    def get_json_cached(self, url: str, *, params: dict | None = None,
                        headers: dict | None = None,
                        ttl_seconds: int | None = None) -> Any:
        """JSON с кэшем в памяти — для справочников и повторно читаемых страниц.
        TTL по умолчанию берётся из http.cache_ttl_seconds."""
        key = url
        if params:
            key = f"{url}?{json.dumps(params, sort_keys=True, ensure_ascii=False)}"
        ttl = self._cfg.cache_ttl_seconds if ttl_seconds is None else ttl_seconds
        hit = self._json_cache.get(key)
        now = datetime.now(timezone.utc)
        if hit and now < hit[0]:
            return hit[1]
        data = self.get_json(url, params=params, headers=headers)
        self._json_cache[key] = (now + timedelta(seconds=ttl), data)
        return data

    # ------------------------------------------------------------ robots.txt

    def can_fetch(self, url: str) -> bool:
        """Проверить robots.txt для URL (результат кэшируется на хост).

        Если robots.txt недоступен — разрешаем доступ, но пишем предупреждение:
        некоторые сайты закрывают robots.txt от ботов целиком.
        """
        if not self._cfg.respect_robots_txt:
            return True
        parts = urlsplit(url)
        root = urlunsplit((parts.scheme, parts.netloc, "/", "", ""))
        if root not in self._robots:
            self._robots[root] = self._load_robots(root)
        rp = self._robots[root]
        if rp is None:
            return True
        allowed = rp.can_fetch(self._cfg.user_agent, url)
        if not allowed:
            log.info("robots.txt запрещает доступ к %s — URL пропущен", url)
        return allowed

    def _load_robots(self, root: str) -> urllib.robotparser.RobotFileParser | None:
        rp = urllib.robotparser.RobotFileParser()
        try:
            resp = self._session.get(
                root + "robots.txt", timeout=self._cfg.timeout_seconds
            )
            if resp.status_code >= 400:
                log.warning("robots.txt для %s вернул %s — продолжаем с осторожностью",
                            root, resp.status_code)
                return None
            rp.parse(resp.text.splitlines())
            return rp
        except requests.RequestException as exc:
            log.warning("robots.txt для %s недоступен (%s) — продолжаем с осторожностью", root, exc)
            return None
