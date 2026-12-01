# -*- coding: utf-8 -*-
"""Загрузка и валидация конфигурации.

Все параметры проекта берутся из config.yaml, секретные значения — из .env
(см. .env.example). В коде нет ни ключевых слов, ни путей, ни порогов.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# app/core/config.py -> app/core -> app -> корень проекта
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Ключи окружения, которые читаются из .env
ENV_KEYS = ("SUPERJOB_APP_ID", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


@dataclass
class HttpConfig:
    timeout_seconds: float
    request_delay_seconds: float
    max_retries: int
    retry_backoff_seconds: float
    user_agent: str
    respect_robots_txt: bool
    cache_ttl_seconds: int


@dataclass
class LoggingConfig:
    level_console: str
    level_file: str
    file: Path
    max_bytes: int
    backups: int


@dataclass
class SalaryConfig:
    norm_workdays_per_month: int
    norm_hours_per_month: int
    norm_shifts_per_month: int
    assumed_rotation_days: int
    ndfl_rate: float
    currency_rates_rur: dict[str, float]


@dataclass
class FilterConfig:
    min_salary_monthly: float
    require_explicit_salary: bool
    salary_range_mode: str          # "min_exceeds_threshold" | "max_reaches_threshold"
    housing_mode: str               # "required" | "preferred"
    search_profession_in_description: bool
    description_snippet_chars: int
    profession_keywords: list[str]
    shift_keywords: list[str]
    housing_keywords: list[str]
    dvfo_regions: list[str]
    dvfo_cities: list[str]


@dataclass
class SourceConfig:
    """Настройки одной площадки. Нестандартные параметры (area_id, шаблоны
    URL, CSS-селекторы) лежат в raw, чтобы код не приходилось менять."""

    name: str
    enabled: bool
    type: str                       # "api" | "scrape"
    base_url: str
    raw: dict[str, Any]


@dataclass
class TelegramConfig:
    enabled: bool
    max_vacancies_in_message: int


@dataclass
class ToastConfig:
    enabled: bool


@dataclass
class NotificationsConfig:
    console: bool
    telegram: TelegramConfig
    toast: ToastConfig


@dataclass
class StorageConfig:
    data_dir: Path
    logs_dir: Path
    db_file: Path
    report_file: Path


@dataclass
class AppConfig:
    http: HttpConfig
    logging: LoggingConfig
    salary: SalaryConfig
    filters: FilterConfig
    storage: StorageConfig
    notifications: NotificationsConfig
    sources: dict[str, SourceConfig]
    env: dict[str, str | None]
    display_timezone: str


def _strict(cls, data: dict, where: str):
    """Строгая сборка dataclass: лишний/пропущенный ключ в config.yaml
    даёт понятную ошибку с указанием секции."""
    try:
        return cls(**data)
    except TypeError as exc:
        raise ValueError(f"Ошибка в секции '{where}' config.yaml: {exc}") from exc


def _resolve_path(value: str) -> Path:
    """Относительные пути в конфиге считаются от корня проекта."""
    p = Path(value)
    return p if p.is_absolute() else PROJECT_ROOT / p


def load_config(path: str | Path | None = None) -> AppConfig:
    """Загрузить config.yaml + .env и вернуть строго типизированную конфигурацию."""
    config_path = Path(path) if path else PROJECT_ROOT / "config.yaml"
    if not config_path.is_absolute():
        config_path = Path.cwd() / config_path
    with open(config_path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    if not isinstance(raw, dict):
        raise ValueError(f"Конфиг {config_path} пуст или имеет неверный формат")

    # .env читаем всегда из корня проекта (независимо от cwd)
    load_dotenv(PROJECT_ROOT / ".env")

    project = raw.get("project", {})
    paths = project.get("paths", {})

    log_raw = dict(raw["logging"])
    log_file = _resolve_path(log_raw["file"])
    log_raw["file"] = log_file

    sources: dict[str, SourceConfig] = {}
    for name, src in raw.get("sources", {}).items():
        sources[name] = SourceConfig(
            name=name,
            enabled=bool(src.get("enabled", False)),
            type=src.get("type", "api"),
            base_url=src.get("base_url", ""),
            raw={k: v for k, v in src.items() if k not in ("enabled", "type", "base_url")},
        )

    notifications_raw = raw.get("notifications", {})

    cfg = AppConfig(
        http=_strict(HttpConfig, raw["http"], "http"),
        logging=_strict(LoggingConfig, log_raw, "logging"),
        salary=_strict(SalaryConfig, raw["salary"], "salary"),
        filters=_strict(FilterConfig, raw["filters"], "filters"),
        storage=StorageConfig(
            data_dir=_resolve_path(paths["data_dir"]),
            logs_dir=_resolve_path(paths["logs_dir"]),
            db_file=_resolve_path(paths["db_file"]),
            report_file=_resolve_path(paths["report_file"]),
        ),
        notifications=NotificationsConfig(
            console=bool(notifications_raw.get("console", True)),
            telegram=_strict(
                TelegramConfig, notifications_raw.get("telegram", {}), "notifications.telegram"
            ),
            toast=_strict(
                ToastConfig, notifications_raw.get("windows_toast", {}), "notifications.windows_toast"
            ),
        ),
        sources=sources,
        env={k: os.getenv(k) for k in ENV_KEYS},
        display_timezone=project.get("display_timezone", "Asia/Vladivostok"),
    )
    _validate(cfg)
    return cfg


def _validate(cfg: AppConfig) -> None:
    """Проверка «логической" корректности конфига — ошибки раньше, чем при запуске."""
    errors: list[str] = []
    if cfg.filters.min_salary_monthly <= 0:
        errors.append("filters.min_salary_monthly должен быть > 0")
    if cfg.filters.salary_range_mode not in ("min_exceeds_threshold", "max_reaches_threshold"):
        errors.append("filters.salary_range_mode: допустимо min_exceeds_threshold | max_reaches_threshold")
    if cfg.filters.housing_mode not in ("required", "preferred"):
        errors.append("filters.housing_mode: допустимо required | preferred")
    if not cfg.filters.profession_keywords:
        errors.append("filters.profession_keywords пуст — нечего искать")
    if not cfg.filters.shift_keywords:
        errors.append("filters.shift_keywords пуст — нечем распознавать вахту")
    if not 0 <= cfg.salary.ndfl_rate < 0.5:
        errors.append("salary.ndfl_rate должен быть в диапазоне [0; 0.5)")
    if cfg.http.request_delay_seconds < 0.5:
        errors.append("http.request_delay_seconds < 0.5 — есть риск бана за агрессивные запросы")
    if not cfg.sources:
        errors.append("sources пуст — нечего мониторить")
    if errors:
        raise ValueError("Конфиг некорректен:\n  - " + "\n  - ".join(errors))
