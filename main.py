# -*- coding: utf-8 -*-
"""Точка входа: сбор вакансий -> фильтры -> SQLite -> Excel -> уведомления.

Запуск:
    python main.py [--config config.yaml] [--dry-run] [--no-excel] [--source hh_ru]

Без окна консоли (автозапуск): pythonw run_monitor.pyw — см. README,
раздел «Автозапуск».
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone

from app.core.config import PROJECT_ROOT, load_config
from app.core.http_client import HttpClient
from app.core.logging_setup import setup_logging
from app.fetchers import build_fetchers
from app.filters.pipeline import FilterPipeline
from app.models.vacancy import Vacancy
from app.notifier import build_notifiers
from app.report.excel_report import build_report
from app.storage.sqlite_store import VacancyStore
from app.utils.text import safe_print

log = logging.getLogger("jobmonitor.main")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Мониторинг вакансий: закупки/снабжение, вахта с жильём, от 200 000 ₽/мес"
    )
    parser.add_argument("--config", default=str(PROJECT_ROOT / "config.yaml"),
                        help="путь к config.yaml (по умолчанию: конфиг рядом с проектом)")
    parser.add_argument("--dry-run", action="store_true",
                        help="только собрать и показать, ничего не писать в БД/Excel")
    parser.add_argument("--no-excel", action="store_true", help="не формировать Excel-отчёт")
    parser.add_argument("--source", help="запустить только один источник (ключ из config.yaml)")
    return parser.parse_args(argv)


def run(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = load_config(args.config)
    setup_logging(cfg)
    cfg.storage.data_dir.mkdir(parents=True, exist_ok=True)
    cfg.storage.logs_dir.mkdir(parents=True, exist_ok=True)

    started = datetime.now(timezone.utc)
    log.info("=== Запуск мониторинга вакансий ===")

    http = HttpClient(cfg.http)
    fetchers = build_fetchers(cfg, http)
    if args.source:
        fetchers = [f for f in fetchers if f.name == args.source]
        if not fetchers:
            log.error("Источник %s не найден среди включённых", args.source)
            return 2

    pipeline = FilterPipeline(cfg.filters, cfg.salary)
    store = VacancyStore(cfg.storage.db_file)

    # 1. Сбор «сырых» вакансий; падение одного источника не останавливает остальные
    all_found: list[Vacancy] = []
    per_source: dict[str, int] = {}
    for fetcher in fetchers:
        try:
            found = fetcher.fetch()
        except Exception:
            log.exception("Источник %s упал — продолжаем без него", fetcher.name)
            found = []
        per_source[fetcher.name] = len(found)
        all_found.extend(found)
        log.info("Источник %s: %d кандидатов до фильтрации", fetcher.name, len(found))

    # 2. Фильтрация
    passed, fstats = pipeline.run(all_found)

    # 3. Дедупликация и сохранение истории
    new = store.filter_new(passed)
    inserted = 0
    if not args.dry_run:
        inserted = store.upsert(passed)
        log.info("БД: %d новых записей, %d уже были в истории (обновлён last_seen)",
                 inserted, len(passed) - inserted)

    # 4. Сводка для консоли/Telegram/лога
    duration = (datetime.now(timezone.utc) - started).total_seconds()
    summary_lines = [
        f"Запуск: {datetime.now().strftime('%d.%m.%Y %H:%M')} ({duration:.0f} сек)",
        f"Собрано сырых вакансий: {fstats.total}",
        f"Прошли фильтры: {fstats.passed}",
        f"Новых (не было в истории): {len(new)}",
    ]
    for name, count in per_source.items():
        summary_lines.append(f"  • {name}: {count} кандидатов")

    # 5. Excel-отчёт (пересоздаётся целиком из накопительной базы)
    if not args.dry_run and not args.no_excel:
        build_report(
            new, store.load_all(), cfg.storage.report_file, summary_lines,
            by_reason=fstats.by_reason,
            min_salary=cfg.filters.min_salary_monthly,
            display_timezone=cfg.display_timezone,
        )
        log.info("Excel-отчёт обновлён: %s", cfg.storage.report_file)

    # 6. Уведомления (только при реальном запуске)
    if not args.dry_run:
        for notifier in build_notifiers(cfg):
            try:
                notifier.notify(new, summary_lines)
            except Exception:
                log.exception("Уведомление через %s не отправилось",
                              type(notifier).__name__)

    report_note = "не формировался" if (args.dry_run or args.no_excel) \
        else str(cfg.storage.report_file)
    safe_print(f"Готово. Новых вакансий: {len(new)}. Отчёт: {report_note}")
    log.info("=== Завершено: сырых %d, прошли %d, новых %d ===",
             fstats.total, fstats.passed, len(new))
    store.close()
    return 0


if __name__ == "__main__":
    sys.exit(run())
