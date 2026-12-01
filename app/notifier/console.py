# -*- coding: utf-8 -*-
"""Консольное уведомление: сводка + топ новых вакансий.

Использует safe_print: при запуске через pythonw stdout отсутствует,
и обычный print привёл бы к падению.
"""
from __future__ import annotations

from ..utils.text import safe_print
from .base import Notifier
from ..models.vacancy import Vacancy


class ConsoleNotifier(Notifier):
    def notify(self, new: list[Vacancy], summary_lines: list[str]) -> None:
        safe_print("")
        safe_print("========== Сводка по новым вакансиям ==========")
        for line in summary_lines:
            safe_print(line)
        if new:
            safe_print("")
            for v in new[:10]:
                safe_print(f"  • {v.title} | {v.company} | {v.region} | {v.url}")
            if len(new) > 10:
                safe_print(f"  … и ещё {len(new) - 10} — см. Excel-отчёт")
        safe_print("================================================")
