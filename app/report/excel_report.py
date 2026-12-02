# -*- coding: utf-8 -*-
"""Excel-отчёт (openpyxl): листы «Новые», «Все», «Сводка» со стилями.

- Заголовки: заливка, белый полужирный шрифт, закрепление, автофильтр.
- Колонка «Ссылка» — кликабельная гиперссылка.
- Строки ДВФО подсвечены жёлтым (приоритет), «требует ручной проверки» — розовым.
- Ширины колонок подбираются по содержимому с ограничением сверху.
Отчёт полностью пересоздаётся на каждом запуске — дубликаты невозможны:
источник данных (SQLite) уже содержит только уникальные ключи.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..models.vacancy import Vacancy
from ..utils.text import truncate

log = logging.getLogger("jobmonitor.report")

HEADERS = [
    "Дата находки", "Источник", "Название", "Компания", "Регион",
    "Зарплата (мин)", "Зарплата (макс)", "Месячный эквив. (нетто, «от»)",
    "Формат (вахта/жильё)", "Ссылка", "Краткое описание",
    "ДВФО", "Требует ручной проверки", "Примечания",
]

_HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
_HEADER_FONT = Font(color="FFFFFF", bold=True)
_DVFO_FILL = PatternFill("solid", fgColor="FFF2CC")     # мягкий жёлтый — приоритет ДВФО
_MANUAL_FILL = PatternFill("solid", fgColor="FCE4EC")   # розовый — требует ручной проверки
_THIN = Side(style="thin", color="D9D9D9")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_WIDTH_CAPS = {3: 36, 4: 26, 10: 40, 11: 60, 14: 40}    # ограничение для «широких» колонок


def _flag(value: bool) -> str:
    return "да" if value else "—"


def _num(value: float | None) -> float | None:
    return round(value) if value is not None else None


def _format_found_at(value: datetime | None, tz_name: str) -> str:
    if value is None:
        return ""
    try:
        from zoneinfo import ZoneInfo
        return value.astimezone(ZoneInfo(tz_name)).strftime("%d.%m.%Y %H:%M")
    except Exception:
        return value.strftime("%d.%m.%Y %H:%M") + " UTC"


def _vacancy_row(v: Vacancy, snippet_chars: int, tz_name: str) -> list:
    housing = "вахта" if v.is_vakhata else "не вахта"
    if v.housing_provided:
        housing += " + жильё"
    return [
        _format_found_at(v.found_at, tz_name),
        v.source,
        v.title,
        v.company,
        v.region,
        _num(v.salary_min),
        _num(v.salary_max),
        _num(v.salary_monthly_min),
        housing,
        v.url,
        truncate(v.description, snippet_chars),
        _flag(v.dvfo),
        _flag(v.needs_manual_check),
        "; ".join(v.notes),
    ]


def _write_sheet(ws, rows: list[list], *, snippet_chars: int, tz_name: str) -> None:
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(vertical="center", horizontal="center", wrap_text=True)
    ws.freeze_panes = "A2"

    for row_idx, row in enumerate(rows, start=2):
        ws.append(row)
        for col in (6, 7, 8):                      # зарплаты — числовой формат
            cell = ws.cell(row=row_idx, column=col)
            if cell.value is not None:
                cell.number_format = "#,##0"
        link_cell = ws.cell(row=row_idx, column=10)
        if row[9]:
            link_cell.hyperlink = row[9]
            link_cell.font = Font(color="0563C1", underline="single")
        for col in (11, 14):                       # описание и примечания — перенос строк
            ws.cell(row=row_idx, column=col).alignment = Alignment(wrap_text=True, vertical="top")
        if row[11] == "да":                        # ДВФО — вся строка жёлтым
            for c in ws[row_idx]:
                c.fill = _DVFO_FILL
        if row[12] == "да":                        # ручная проверка — ячейка розовым
            ws.cell(row=row_idx, column=13).fill = _MANUAL_FILL
        for c in ws[row_idx]:
            c.border = _BORDER
        if row[10]:
            ws.row_dimensions[row_idx].height = 42  # читаемость перенесённого описания

    ws.auto_filter.ref = ws.dimensions
    _auto_width(ws, rows)


def _auto_width(ws, rows: list[list]) -> None:
    for col_idx in range(1, len(HEADERS) + 1):
        cap = _WIDTH_CAPS.get(col_idx, 22)
        content_max = max((len(str(r[col_idx - 1])) for r in rows), default=0)
        width = max(10, min(cap, max(content_max + 2, len(HEADERS[col_idx - 1]) + 2)))
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def _write_summary(ws, summary_lines: list[str], by_reason: dict[str, int] | None,
                   min_salary: float | None, generated_at: datetime, tz_name: str) -> None:
    ws.column_dimensions["A"].width = 72
    ws.column_dimensions["B"].width = 12

    ws.append(["Сводка запуска"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["Отчёт сформирован", _format_found_at(generated_at, tz_name)])
    for line in summary_lines:
        ws.append([line])

    ws.append([])
    ws.append(["Причины отбраковки (последний запуск)"])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    for reason, count in sorted((by_reason or {}).items(), key=lambda kv: -kv[1]):
        ws.append([reason, count])

    ws.append([])
    if min_salary:
        ws.append([f"Порог зарплаты: {min_salary:,.0f} ₽/мес нетто".replace(",", " ")])


def build_report(new: list[Vacancy], all_vacancies: list[Vacancy], path: Path,
                 summary_lines: list[str], *, by_reason: dict[str, int] | None = None,
                 min_salary: float | None = None,
                 display_timezone: str = "Asia/Vladivostok") -> Path:
    """Собрать и сохранить Excel-отчёт. Возвращает путь к файлу."""
    path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    snippet_chars = 300

    wb = Workbook()

    ws_new = wb.active
    ws_new.title = "Новые"
    _write_sheet(
        ws_new,
        [_vacancy_row(v, snippet_chars, display_timezone) for v in new],
        snippet_chars=snippet_chars, tz_name=display_timezone,
    )
    if not new:
        ws_new.cell(row=2, column=1, value="Новых вакансий в этом запуске нет"
                    ).font = Font(italic=True, color="808080")

    ws_all = wb.create_sheet("Все")
    _write_sheet(
        ws_all,
        [_vacancy_row(v, snippet_chars, display_timezone) for v in all_vacancies],
        snippet_chars=snippet_chars, tz_name=display_timezone,
    )
    if not all_vacancies:
        ws_all.cell(row=2, column=1, value="База пока пуста"
                    ).font = Font(italic=True, color="808080")

    ws_sum = wb.create_sheet("Сводка")
    _write_summary(ws_sum, summary_lines, by_reason, min_salary, now, display_timezone)

    wb.save(path)
    log.info("Excel-отчёт сохранён: %s (новых: %d, всего в базе: %d)",
             path, len(new), len(all_vacancies))
    return path
