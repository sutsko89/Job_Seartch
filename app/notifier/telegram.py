# -*- coding: utf-8 -*-
"""Telegram-уведомления через Bot API (только requests, без лишних зависимостей).

Формат сообщений — HTML с экранированием: названия вакансий могут содержать
символы, ломающие Markdown-разметку Telegram.
"""
from __future__ import annotations

import html
import logging

import requests

from .base import Notifier
from ..models.vacancy import Vacancy
from ..utils.text import fmt_money

log = logging.getLogger("jobmonitor.notify.telegram")


class TelegramNotifier(Notifier):
    def __init__(self, token: str, chat_id: str, max_vacancies: int = 10,
                 timeout: float = 15.0):
        self._url = f"https://api.telegram.org/bot{token}/sendMessage"
        self._chat_id = chat_id
        self._max = max_vacancies
        self._timeout = timeout

    def notify(self, new: list[Vacancy], summary_lines: list[str]) -> None:
        text = self._build_message(new, summary_lines)
        self._send(text)

    def _build_message(self, new: list[Vacancy], summary_lines: list[str]) -> str:
        lines = [html.escape(line) for line in summary_lines]
        if new:
            lines.append("")
            for v in new[: self._max]:
                salary = ""
                if v.salary_monthly_min:
                    salary = f" ({fmt_money(v.salary_monthly_min)} ₽/мес нетто)"
                title = html.escape(v.title)
                lines.append(f"• <a href=\"{html.escape(v.url, quote=True)}\">{title}</a>"
                             f" — {html.escape(v.company)}, {html.escape(v.region)}{salary}")
            if len(new) > self._max:
                lines.append(f"… и ещё {len(new) - self._max} — смотрите Excel-отчёт")
        return "\n".join(lines)

    def _send(self, text: str) -> None:
        # Telegram ограничивает длину сообщения ~4096 символов; режем с запасом
        for start in range(0, len(text), 3900):
            chunk = text[start: start + 3900]
            try:
                resp = requests.post(self._url, json={
                    "chat_id": self._chat_id,
                    "text": chunk,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                }, timeout=self._timeout)
                if resp.status_code != 200:
                    log.warning("Telegram вернул %s: %s", resp.status_code, resp.text[:200])
            except requests.RequestException as exc:
                log.warning("Не удалось отправить уведомление в Telegram: %s", exc)
