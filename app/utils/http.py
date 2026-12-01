"""HTTP-клиент: единая точка всех сетевых запросов приложения.

Возлагает на себя:
* rate limiting — минимальная пауза между любыми запросами (min_interval);
* retry с экспоненциальной задержкой при сетевых сбоях и кодах 429/5xx
  (с учётом заголовка Retry-After);
* таймауты;
* простой TTL-кэш GET-ответов (справочники и повторные страницы).
"""
from __future__ import annotations

import logging
import random
import time
from typing import Any

import requests

from app.config import HttpConfig

log = logging.getLogger(__name__)

_RETRY_STATUSES = {429, 500, 502, 503, 504}


class HttpError(RuntimeError):
    """Запрос не удался после всех повторов."""


class HttpClient:
    def __init__(self, cfg: HttpConfig) -> None:
        self._cfg = cfg
        self._session = requests.Session()
        self._session.headers["User-Agent"] = cfg.user_agent
        self._last_request_at = 0.0
        # ключ кэша -> (монотонное время, Response)
        self._cache: dict[str, tuple[float, requests.Response]] = {}

    # ----------------------------- public ------------------------------

    def get(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> requests.Response:
        cache_key = self._cache_key(url, params)
        cached = self._cache_get(cache_key)
        if cached is not None:
            log.debug("Кэш: %s", url)
            return cached
        response = self._request("GET", url, params=params, headers=headers)
        self._cache[cache_key] = (time.monotonic(), response)
        return response

    def post(
        self,
        url: str,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> requests.Response:
        # POST не кэшируем (отправка уведомлений и т.п.)
        return self._request("POST", url, data=data, headers=headers)

    # ----------------------------- internal ------------------------------

    @staticmethod
    def _cache_key(url: str, params: dict[str, Any] | None) -> str:
        if not params:
            return url
        query = "&".join(f"{k}={v}" for k, v in sorted(params.items(), key=lambda kv: str(kv[0])))
        return f"{url}?{query}"

    def _cache_get(self, key: str) -> requests.Response | None:
        entry = self._cache.get(key)
        if entry is None:
            return None
        stamp, response = entry
        if time.monotonic() - stamp > self._cfg.cache_ttl:
            self._cache.pop(key, None)
            return None
        return response

    def _rate_limit(self) -> None:
        """Держит паузу между запросами, чтобы не превышать лимиты площадок."""
        wait = self._cfg.min_interval - (time.monotonic() - self._last_request_at)
        if wait > 0:
            time.sleep(wait)
        self._last_request_at = time.monotonic()

    def _sleep_backoff(self, attempt: int) -> None:
        delay = self._cfg.backoff_base * (2**attempt) + random.uniform(0, 0.5)
        log.debug("Пауза перед повтором: %.1f сек", delay)
        time.sleep(delay)

    def _request(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> requests.Response:
        attempts = self._cfg.max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            self._rate_limit()
            try:
                response = self._session.request(
                    method, url, params=params, data=data,
                    headers=headers, timeout=self._cfg.timeout,
                )
            except requests.RequestException as exc:
                last_exc = exc
                log.warning(
                    "Сетевая ошибка (%s %s), попытка %d/%d: %s",
                    method, url, attempt + 1, attempts, exc,
                )
                self._sleep_backoff(attempt)
                continue

            if response.status_code in _RETRY_STATUSES:
                log.warning(
                    "HTTP %s (%s %s), попытка %d/%d",
                    response.status_code, method, url, attempt + 1, attempts,
                )
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    time.sleep(min(int(retry_after), 60))
                else:
                    self._sleep_backoff(attempt)
                continue

            return response

        raise HttpError(
            f"{method} {url} не удался после {attempts} попыток; последняя ошибка: {last_exc}"
        )
