# -*- coding: utf-8 -*-
"""Windows toast-уведомление (plyer).

На не-Windows и без установленного plyer — тихо пропускается:
уведомление никогда не должно ломать основной запуск.
"""
from __future__ import annotations

import logging
import sys

from .base import Notifier
from ..models.vacancy import Vacancy

log = logging.getLogger("jobmonitor.notify.toast")


class ToastNotifier(Notifier):
    def notify(self, new: list[Vacancy], summary_lines: list[str]) -> None:
        if not new:
            return
        if sys.platform != "win32":
            log.debug("toast доступен только на Windows — пропускаем")
            return
        try:
            from plyer import notification
        except ImportError:
            log.warning("plyer не установлен (pip install plyer) — toast пропущен")
            return
        first = new[0]
        title = "Новая вакансия" if len(new) == 1 else f"Новые вакансии: {len(new)}"
        message = f"{first.title} — {first.company}\nПодробности в Excel-отчёте."
        try:
            notification.notify(
                title=title, message=message[:250],
                app_name="Job Monitor", timeout=10,
            )
        except Exception as exc:
            log.warning("Не удалось показать toast: %s", exc)
