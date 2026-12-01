"""Загрузка и валидация конфигурации.

Все параметры читаются из YAML-файла (по умолчанию config.yaml в корне
проекта). Секреты (ключи API) берутся из переменных окружения / .env
в момент использования и в конфиге не хранятся.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# Корень проекта — папка, где лежит main.py (на два уровня выше app/config.py).
BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------- dataclasses ------------------------------

@dataclass
class PathsConfig:
    data_dir: Path
    reports_dir: Path
    logs_dir: Path
    db_filename: str
    excel_filename: str


@dataclass
class LoggingConfig:
    filename: str
    console_level: str
    file_level: str
    max_bytes: int
    backup_count: int


@dataclass
class HttpConfig:
    timeout: float
    max_retries: int
    backoff_base: float
    min_interval: float
    cache_ttl: float
    user_agent: str


@dataclass
class ProfessionConfig:
    keywords: list[str]
    search_in_description: bool


@dataclass
class SalaryConfig:
    threshold_monthly: float
    hours_per_month: float
    shifts_per_month: float
    vakhta_days: int
    gross_to_net: bool
    currency_rates: dict[str, float] = field(default_factory=dict)


@dataclass
class WorkFormatConfig:
    require_vakhta: bool
    require_housing: bool
    fetch_details: bool
    vakhta_keywords: list[str]
    housing_keywords: list[str]


@dataclass
class RegionConfig:
    dvfo_area_ids: list[int]
    dvfo_markers: list[str]


@dataclass
class FiltersConfig:
    profession: ProfessionConfig
    salary: SalaryConfig
    workformat: WorkFormatConfig
    region: RegionConfig


@dataclass
class HhRuSourceConfig:
    enabled: bool
    base_url: str
    area_id: int
    period_days: int
    per_page: int
    max_pages: int
    search_field: str
    only_with_salary: bool
    keywords_per_query: int
    fetch_details: bool


@dataclass
class SuperJobSourceConfig:
    enabled: bool
    base_url: str
    count: int
    max_pages: int
    no_agreement: bool


@dataclass
class RabotaRuSourceConfig:
    enabled: bool
    base_url: str


@dataclass
class SourcesConfig:
    hhru: HhRuSourceConfig
    superjob: SuperJobSourceConfig
    rabotaru: RabotaRuSourceConfig


@dataclass
class TelegramConfig:
    enabled: bool
    api_base: str
    max_vacancies: int


@dataclass
class ToastConfig:
    enabled: bool


@dataclass
class NotificationsConfig:
    console: bool
    telegram: TelegramConfig
    toast: ToastConfig


@dataclass
class AppConfig:
    base_dir: Path
    paths: PathsConfig
    logging: LoggingConfig
    http: HttpConfig
    filters: FiltersConfig
    sources: SourcesConfig
    notifications: NotificationsConfig


# ---------------------------- helpers ------------------------------

def env(name: str, default: str = "") -> str:
    """Переменная окружения (после load_dotenv учитывает и .env)."""
    return os.getenv(name, default).strip()


def _get(data: dict[str, Any], key: str, default: Any, cast: type | None = None) -> Any:
    value = data.get(key, default)
    if cast is not None and value is not None and not isinstance(value, cast):
        try:
            value = cast(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Некорректное значение «{key}»: {value!r} ({exc})") from exc
    return value


def _require_list(data: dict[str, Any], key: str) -> list[str]:
    value = data.get(key)
    if not isinstance(value, list) or not value:
        raise ValueError(f"В конфиге не задан обязательный список «{key}»")
    return [str(item) for item in value]


# ---------------------------- loader ------------------------------

def load_config(config_path: Path | str = BASE_DIR / "config.yaml") -> AppConfig:
    """Читает YAML и возвращает строго типизированный AppConfig."""
    path = Path(config_path)
    if not path.is_file():
        raise FileNotFoundError(f"Конфиг не найден: {path}")

    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Пустой или некорректный конфиг: {path}")

    load_dotenv(BASE_DIR / ".env")

    # --- paths ---
    p = raw.get("paths") or {}
    paths = PathsConfig(
        data_dir=BASE_DIR / _get(p, "data_dir", "data", str),
        reports_dir=BASE_DIR / _get(p, "reports_dir", "reports", str),
        logs_dir=BASE_DIR / _get(p, "logs_dir", "logs", str),
        db_filename=_get(p, "db_filename", "vacancies.db", str),
        excel_filename=_get(p, "excel_filename", "job_vacancies_report.xlsx", str),
    )

    # --- logging ---
    lg = raw.get("logging") or {}
    logging_cfg = LoggingConfig(
        filename=_get(lg, "filename", "app.log", str),
        console_level=_get(lg, "console_level", "INFO", str).upper(),
        file_level=_get(lg, "file_level", "DEBUG", str).upper(),
        max_bytes=int(_get(lg, "max_bytes", 2_000_000)),
        backup_count=int(_get(lg, "backup_count", 5)),
    )

    # --- http ---
    h = raw.get("http") or {}
    http_cfg = HttpConfig(
        timeout=float(_get(h, "timeout", 20)),
        max_retries=int(_get(h, "max_retries", 4)),
        backoff_base=float(_get(h, "backoff_base", 1.5)),
        min_interval=float(_get(h, "min_interval", 0.5)),
        cache_ttl=float(_get(h, "cache_ttl", 900)),
        user_agent=_get(h, "user_agent", "job-search-monitor/1.0", str),
    )

    # --- filters ---
    f = raw.get("filters") or {}

    prof = f.get("profession") or {}
    profession = ProfessionConfig(
        keywords=_require_list(prof, "keywords"),
        search_in_description=bool(_get(prof, "search_in_description", False)),
    )

    sal = f.get("salary") or {}
    rates_raw = sal.get("currency_rates") or {}
    salary = SalaryConfig(
        threshold_monthly=float(_get(sal, "threshold_monthly", 200_000)),
        hours_per_month=float(_get(sal, "hours_per_month", 168)),
        shifts_per_month=float(_get(sal, "shifts_per_month", 15)),
        vakhta_days=int(_get(sal, "vakhta_days", 0)),
        gross_to_net=bool(_get(sal, "gross_to_net", False)),
        currency_rates={str(k).upper(): float(v) for k, v in rates_raw.items()},
    )

    wf = f.get("workformat") or {}
    workformat = WorkFormatConfig(
        require_vakhta=bool(_get(wf, "require_vakhta", True)),
        require_housing=bool(_get(wf, "require_housing", True)),
        fetch_details=bool(_get(wf, "fetch_details", True)),
        vakhta_keywords=_require_list(wf, "vakhta_keywords"),
        housing_keywords=_require_list(wf, "housing_keywords"),
    )

    reg = f.get("region") or {}
    region = RegionConfig(
        dvfo_area_ids=[int(x) for x in (reg.get("dvfo_area_ids") or [])],
        dvfo_markers=[str(x) for x in (reg.get("dvfo_markers") or [])],
    )

    filters = FiltersConfig(
        profession=profession, salary=salary, workformat=workformat, region=region
    )

    # --- sources ---
    s = raw.get("sources") or {}
    hh = s.get("hhru") or {}
    hhru = HhRuSourceConfig(
        enabled=bool(_get(hh, "enabled", False)),
        base_url=_get(hh, "base_url", "https://api.hh.ru", str),
        area_id=int(_get(hh, "area_id", 113)),
        period_days=int(_get(hh, "period_days", 30)),
        per_page=int(_get(hh, "per_page", 100)),
        max_pages=int(_get(hh, "max_pages", 10)),
        search_field=_get(hh, "search_field", "name", str),
        only_with_salary=bool(_get(hh, "only_with_salary", True)),
        keywords_per_query=int(_get(hh, "keywords_per_query", 5)),
        fetch_details=bool(_get(hh, "fetch_details", True)),
    )
    sj = s.get("superjob") or {}
    superjob = SuperJobSourceConfig(
        enabled=bool(_get(sj, "enabled", False)),
        base_url=_get(sj, "base_url", "https://api.superjob.ru/2.0", str),
        count=int(_get(sj, "count", 20)),
        max_pages=int(_get(sj, "max_pages", 5)),
        no_agreement=bool(_get(sj, "no_agreement", True)),
    )
    rr = s.get("rabotaru") or {}
    rabotaru = RabotaRuSourceConfig(
        enabled=bool(_get(rr, "enabled", False)),
        base_url=_get(rr, "base_url", "", str),
    )
    if not (hhru.enabled or superjob.enabled or rabotaru.enabled):
        raise ValueError("Все источники отключены (sources.*.enabled=false) — нечего собирать")

    # --- notifications ---
    n = raw.get("notifications") or {}
    tg = n.get("telegram") or {}
    ts = n.get("toast") or {}
    notifications = NotificationsConfig(
        console=bool(_get(n, "console", True)),
        telegram=TelegramConfig(
            enabled=bool(_get(tg, "enabled", False)),
            api_base=_get(tg, "api_base", "https://api.telegram.org", str),
            max_vacancies=int(_get(tg, "max_vacancies", 10)),
        ),
        toast=ToastConfig(enabled=bool(_get(ts, "enabled", False))),
    )

    return AppConfig(
        base_dir=BASE_DIR,
        paths=paths,
        logging=logging_cfg,
        http=http_cfg,
        filters=filters,
        sources=SourcesConfig(hhru=hhru, superjob=superjob, rabotaru=rabotaru),
        notifications=notifications,
    )
