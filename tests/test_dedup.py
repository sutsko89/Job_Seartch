# -*- coding: utf-8 -*-
"""Тесты дедупликации: стабильность ключа, нормализация URL, идемпотентность SQLite."""
from app.models.vacancy import Vacancy, normalize_url_for_id
from app.storage.sqlite_store import VacancyStore


def make_vacancy(source="hh_ru", external_id="123", url="https://hh.ru/vacancy/123", **kw):
    base = dict(source=source, external_id=external_id, title="Менеджер по закупкам",
                company="ООО Тест", region="Москва", url=url)
    base.update(kw)
    return Vacancy(**base)


def test_dedup_key_stable():
    v1 = make_vacancy()
    v2 = make_vacancy()
    assert v1.dedup_key() == v2.dedup_key()


def test_dedup_key_scoped_by_source():
    # одинаковый id у разных площадок — разные вакансии
    v_hh = make_vacancy(source="hh_ru", external_id="123")
    v_sj = make_vacancy(source="superjob", external_id="123")
    assert v_hh.dedup_key() != v_sj.dedup_key()


def test_url_normalization_ignores_utm():
    u1 = "https://site.ru/vacancy/999?utm_source=yandex&utm_campaign=x"
    u2 = "https://site.ru/vacancy/999/"
    u3 = "https://site.ru/vacancy/999?id=777"
    assert normalize_url_for_id(u1) == normalize_url_for_id(u2)
    assert normalize_url_for_id(u1) != normalize_url_for_id(u3)


def test_store_idempotent(tmp_path):
    store = VacancyStore(tmp_path / "history.sqlite3")

    first_run = store.filter_new([make_vacancy()])
    assert len(first_run) == 1
    assert store.upsert(first_run) == 1

    # повторный прогон той же вакансии: ничего нового, дубликата нет
    second_run = store.filter_new([make_vacancy()])
    assert second_run == []
    assert store.upsert([make_vacancy()]) == 0
    assert len(store.load_all()) == 1


def test_store_first_seen_preserved(tmp_path):
    store = VacancyStore(tmp_path / "history.sqlite3")
    v = make_vacancy()
    store.upsert([v])
    first_seen_before = store.load_all()[0].found_at

    # имитируем следующий запуск: found_at свежее, но БД хранит первое
    v_again = make_vacancy()
    store.upsert([v_again])
    assert store.load_all()[0].found_at == first_seen_before


def test_store_multiple_sources(tmp_path):
    store = VacancyStore(tmp_path / "history.sqlite3")
    items = [make_vacancy(source="hh_ru", external_id="1"),
             make_vacancy(source="superjob", external_id="1"),
             make_vacancy(source="rabota_ru", external_id="https://site.ru/vacancy/9")]
    assert store.upsert(items) == 3
    assert len(store.load_all()) == 3
