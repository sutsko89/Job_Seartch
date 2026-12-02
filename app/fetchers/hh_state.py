# -*- coding: utf-8 -*-
"""Разбор HTML-страниц hh.ru: скрытый JSON и блок описания вакансии.

С апреля 2026 анонимные запросы к api.hh.ru/vacancies возвращают 403 —
публичный API закрыт. Резервный канал fetcher'а — те же данные с публичных
страниц сайта:

- страница поиска ``https://hh.ru/search/vacancy`` серверно рендерит JSON
  с выдачей внутрь ``<template id="HH-Lux-InitialState">``;
- страница вакансии ``https://hh.ru/vacancy/{id}`` содержит полное описание
  в блоке ``<div data-qa="vacancy-description">``.

Модуль не ходит в сеть — только парсинг строк, легко покрывается тестами.
Внутри template hh вставляет HTML-комментарии между кусками JSON
(след SSR-рендера), поэтому перед json.loads комментарии вырезаются.
"""
from __future__ import annotations

import json
import logging
import re
from html.parser import HTMLParser

log = logging.getLogger("jobmonitor.fetchers.hh_state")

_STATE_TEMPLATE_ID = "HH-Lux-InitialState"
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)

# Блочные теги: при сборе текста описания после них вставляем перевод строки,
# чтобы элементы списка/абзацы не слипались в одну «кашу».
_BLOCK_TAGS = frozenset({
    "p", "div", "li", "ul", "ol", "br", "tr", "table",
    "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
})


class _TemplateExtractor(HTMLParser):
    """Собирает текст <template id="...">, учитывая вложенные <template>."""

    def __init__(self, template_id: str):
        super().__init__(convert_charrefs=True)
        self._template_id = template_id
        self._capture = False
        self._depth = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != "template":
            return
        if not self._capture:
            if dict(attrs).get("id") == self._template_id:
                self._capture = True
                self._depth = 1
        else:
            self._depth += 1

    def handle_endtag(self, tag):
        if self._capture and tag == "template":
            self._depth -= 1
            if self._depth == 0:
                self._capture = False

    def handle_data(self, data):
        if self._capture:
            self.chunks.append(data)


class _QaBlockExtractor(HTMLParser):
    """Собирает текст <div data-qa="..."> с учётом вложенности <div>.

    Блочные теги дают перевод строки, остальные тексты склеиваются.
    """

    def __init__(self, qa_name: str):
        super().__init__(convert_charrefs=True)
        self._qa_name = qa_name
        self._capture = False
        self._depth = 0
        self._chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        if not self._capture:
            if tag == "div" and dict(attrs).get("data-qa") == self._qa_name:
                self._capture = True
                self._depth = 1
            return
        if tag == "div":
            self._depth += 1
        if tag in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        if self._capture and tag == "div":
            self._depth -= 1
            if self._depth == 0:
                self._capture = False

    def handle_data(self, data):
        if self._capture:
            self._chunks.append(data)

    def text(self) -> str:
        return "".join(self._chunks)


def extract_initial_state(html: str) -> dict:
    """JSON состояния страницы hh.ru из <template id="HH-Lux-InitialState">.

    Возвращает {} если template не найден или JSON не разобрался —
    вызывающий код считает это «страница без выдачи» и продолжает работу.
    """
    parser = _TemplateExtractor(_STATE_TEMPLATE_ID)
    parser.feed(html)
    raw = _COMMENT_RE.sub("", "".join(parser.chunks))
    try:
        return json.loads(raw)
    except ValueError:
        log.warning("hh.ru: HH-Lux-InitialState не разобрался (сырой текст %d байт)", len(raw))
        return {}


def extract_vacancy_description(html: str) -> str:
    """Полный текст описания вакансии из <div data-qa="vacancy-description">.

    Возвращает сырой текст (с переводами строк после блочных тегов);
    нормализация пробелов — на стороне вызова (utils.text.clean).
    """
    parser = _QaBlockExtractor("vacancy-description")
    parser.feed(html)
    return parser.text().strip()
