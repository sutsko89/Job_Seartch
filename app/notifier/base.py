# -*- coding: utf-8 -*-
"""Базовый интерфейс уведомлений."""
from __future__ import annotations

from abc import ABC, abstractmethod

from ..models.vacancy import Vacancy


class Notifier(ABC):
    """Уведомление не должно ронять основной поток: реализации ловят
    свои ошибки внутри и пишут в лог."""

    @abstractmethod
    def notify(self, new: list[Vacancy], summary_lines: list[str]) -> None:
        """Отправить сводку о новых вакансиях текущего запуска."""
