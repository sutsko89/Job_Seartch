# -*- coding: utf-8 -*-
"""Уведомления: базовый интерфейс и фабрика по config.yaml."""
from __future__ import annotations

import logging

from ..core.config import AppConfig
from .base import Notifier
from .console import ConsoleNotifier
from .telegram import TelegramNotifier
from .toast import ToastNotifier

log = logging.getLogger("jobmonitor.notify")


def build_notifiers(cfg: AppConfig) -> list[Notifier]:
    notifiers: list[Notifier] = []
    ncfg = cfg.notifications

    if ncfg.console:
        notifiers.append(ConsoleNotifier())

    if ncfg.telegram.enabled:
        token = cfg.env.get("TELEGRAM_BOT_TOKEN") or ""
        chat_id = cfg.env.get("TELEGRAM_CHAT_ID") or ""
        if token and chat_id:
            notifiers.append(
                TelegramNotifier(token, chat_id, ncfg.telegram.max_vacancies_in_message)
            )
        else:
            log.warning("Telegram включён в конфиге, но TELEGRAM_BOT_TOKEN/"
                        "TELEGRAM_CHAT_ID не заданы в .env — уведомления пропущены")

    if ncfg.toast.enabled:
        notifiers.append(ToastNotifier())

    return notifiers
