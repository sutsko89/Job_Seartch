# -*- coding: utf-8 -*-
"""Настройка логирования: консоль + ротация файлов logs/app.log.

Уровни для консоли и файла настраиваются в config.yaml (logging.*).
При запуске через pythonw (нет консоли) StreamHandler просто не добавляется.
"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from .config import AppConfig

_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def setup_logging(cfg: AppConfig) -> logging.Logger:
    """Идемпотентно настроить логгер 'jobmonitor' и вернуть его."""
    logger = logging.getLogger("jobmonitor")
    if logger.handlers:                      # повторный вызов (тесты, импорты) — не дублируем
        return logger

    logger.setLevel(logging.DEBUG)
    formatter = logging.Formatter(_FORMAT)

    # Консоль существует только при обычном запуске (python.main.py);
    # при pythonw sys.stderr равен None.
    if sys.stderr is not None:
        console = logging.StreamHandler(sys.stderr)
        console.setLevel(getattr(logging, cfg.logging.level_console.upper(), logging.INFO))
        console.setFormatter(formatter)
        logger.addHandler(console)

    cfg.logging.file.parent.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        cfg.logging.file,
        maxBytes=cfg.logging.max_bytes,
        backupCount=cfg.logging.backups,
        encoding="utf-8",
    )
    file_handler.setLevel(getattr(logging, cfg.logging.level_file.upper(), logging.DEBUG))
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    logger.propagate = False
    return logger
