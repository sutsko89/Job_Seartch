# -*- coding: utf-8 -*-
"""История вакансий в SQLite: дедупликация и накопительная база.

База лежит рядом со скриптом (data/history.sqlite3 по умолчанию).
Ключ дедупликации — sha256(source + external_id), поэтому повторные
запуски идемпотентны: существующие записи не дублируются, у них
обновляется только last_seen.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ..models.vacancy import Vacancy

log = logging.getLogger("jobmonitor.storage")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS vacancies (
    dedup_key   TEXT PRIMARY KEY,
    source      TEXT NOT NULL,
    external_id TEXT NOT NULL,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    payload     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_vacancies_source ON vacancies (source);
"""


class VacancyStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def known_keys(self) -> set[str]:
        cur = self._conn.execute("SELECT dedup_key FROM vacancies")
        return {row[0] for row in cur}

    def filter_new(self, vacancies: list[Vacancy]) -> list[Vacancy]:
        """Только вакансии, которых ещё нет в истории (для листа «Новые»)."""
        known = self.known_keys()
        return [v for v in vacancies if v.dedup_key() not in known]

    def upsert(self, vacancies: list[Vacancy]) -> int:
        """Сохранить вакансии. Возвращает число действительно новых записей.
        Повторные записи не дублируются: payload остаётся неизменным
        (first_seen сохраняется), обновляется только last_seen."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        known = self.known_keys()
        inserted = 0
        for v in vacancies:
            key = v.dedup_key()
            if v.found_at is None:
                v.found_at = datetime.now(timezone.utc)
            if key in known:
                self._conn.execute(
                    "UPDATE vacancies SET last_seen = ? WHERE dedup_key = ?", (now, key)
                )
            else:
                self._conn.execute(
                    "INSERT INTO vacancies "
                    "(dedup_key, source, external_id, first_seen, last_seen, payload) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (key, v.source, v.external_id, now, now,
                     json.dumps(v.as_dict(), ensure_ascii=False)),
                )
                known.add(key)
                inserted += 1
        self._conn.commit()
        return inserted

    def load_all(self) -> list[Vacancy]:
        """Вся накопительная база (для листа «Все»), новые сверху."""
        cur = self._conn.execute("SELECT payload FROM vacancies ORDER BY first_seen DESC")
        result: list[Vacancy] = []
        for (payload,) in cur:
            try:
                result.append(Vacancy.from_dict(json.loads(payload)))
            except Exception:
                log.exception("Не удалось восстановить вакансию из БД — запись пропущена")
        return result

    def close(self) -> None:
        self._conn.close()
