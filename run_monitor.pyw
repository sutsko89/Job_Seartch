# -*- coding: utf-8 -*-
"""Точка входа без консольного окна: pythonw run_monitor.pyw

Используется для автозапуска на Windows (Планировщик заданий / автозагрузка).
Все исключения пишутся в logs/app.log — диагностика возможна даже без консоли.
"""
from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))


def _bootstrap_logging() -> None:
    """Минимальный лог-обработчик ДО загрузки конфига: если config.yaml битый,
    причина всё равно окажется в файле лога."""
    logs_dir = PROJECT_DIR / "logs"
    logs_dir.mkdir(exist_ok=True)
    handler = RotatingFileHandler(
        logs_dir / "app.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
    )
    root = logging.getLogger("jobmonitor")
    if not root.handlers:
        root.addHandler(handler)
    root.setLevel(logging.DEBUG)


def main() -> int:
    from app.core.config import load_config
    from app.core.logging_setup import setup_logging
    from main import run

    cfg = load_config()
    setup_logging(cfg)
    logging.getLogger("jobmonitor").info("Запуск через pythonw (без консоли)")
    return run(sys.argv[1:])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        try:
            _bootstrap_logging()
            logging.getLogger("jobmonitor").critical(
                "Критическая ошибка:\n%s", traceback.format_exc()
            )
        except Exception:
            pass
        raise
