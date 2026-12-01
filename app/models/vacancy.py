# -*- coding: utf-8 -*-
"""Универсальная модель вакансии, общая для всех источников.

Fetchers заполняют «сырые" поля (зарплата как на площадке, период, gross),
фильтры добавляют расчётные поля (месячный нетто-эквивалент, флаги).
"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field, fields as dataclass_fields
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


@dataclass
class Vacancy:
    source: str                     # ключ источника из config.yaml: "hh_ru" | "superjob" | ...
    external_id: str                # id площадки либо нормализованный URL (для HTML-парсера)
    title: str
    company: str
    region: str
    url: str
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str = "RUR"
    salary_period: str = "monthly"  # monthly|daily|hourly|shift|rotation|project|annual|unknown
    gross: bool | None = None       # True — сумма до вычета НДФЛ; None — не указано (считаем net)
    description: str = ""
    found_at: datetime | None = None
    # --- «сырые" сигналы от источника ------------------------------------
    schedule_is_shift: bool = False  # у hh.ru schedule.id == "shift" («Вахтовый метод»)
    # --- заполняются фильтрами -------------------------------------------
    is_vakhata: bool = False
    housing_provided: bool = False
    dvfo: bool = False
    needs_manual_check: bool = False
    notes: list[str] = field(default_factory=list)
    salary_monthly_min: float | None = None
    salary_monthly_max: float | None = None

    def dedup_key(self) -> str:
        """Стабильный ключ дедупликации: sha256(source + external_id).

        Повторные находки одной и той же вакансии (в т.ч. в разных запусках)
        дают одинаковый ключ — база не засоряется дубликатами.
        """
        return hashlib.sha256(f"{self.source}:{self.external_id}".encode("utf-8")).hexdigest()

    def as_dict(self) -> dict:
        d = asdict(self)
        d["found_at"] = self.found_at.isoformat() if self.found_at else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Vacancy":
        """Восстановить из JSON (payload в SQLite). Неизвестные поля игнорируем,
        чтобы старые записи в БД не ломали новые версии кода."""
        data = dict(d)
        found_at = data.get("found_at")
        if isinstance(found_at, str):
            data["found_at"] = datetime.fromisoformat(found_at)
        known = {f.name for f in dataclass_fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


def normalize_url_for_id(url: str) -> str:
    """Нормализовать URL для использования как external_id (HTML-источники без id).

    Оставляем схему/хост/путь и только параметры с «id" в имени;
    utm-* и прочий мусор отбрасываем — ключ остаётся стабильным между запусками.
    """
    parts = urlsplit(url)
    keep = [(k, v) for k, v in parse_qsl(parts.query) if "id" in k.lower()]
    query = urlencode(keep)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), query, ""))
