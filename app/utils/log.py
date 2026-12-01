"""Настройка логирования: файл с ротацией + консоль с разными уровнями.

Скрипт часто работает без окна (pythonw, Планировщик заданий) — весь
диагностический вывод идёт в logs/app.log (DEBUG), в консоль (если есть) —
краткий INFO.
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.config import LoggingConfig

_FMT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"


def setup_logging(
    log_dir: Path,
    cfg: LoggingConfig,
    console_level_override: str | None = None,
) -> Path:
    """Создаёт обработчики логов. Возвращает путь к файлу лога.

    Функция идемпотентна: повторный вызов (например, в тестах) не плодит
    дублирующие обработчики.
    """
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / cfg.filename

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = logging.Formatter(_FMT)

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=cfg.max_bytes,
        backupCount=cfg.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(getattr(logging, cfg.file_level, logging.DEBUG))
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_level = (console_level_override or cfg.console_level).upper()
    console_handler.setLevel(getattr(logging, console_level, logging.INFO))
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    return log_path
