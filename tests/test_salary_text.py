# -*- coding: utf-8 -*-
"""Тесты разбора зарплаты из текста (HTML-источники)."""
from app.utils.salary_text import parse_salary_text


def test_range_with_currency():
    assert parse_salary_text("200 000 – 300 000 руб. на руки") == (200000, 300000, "monthly")


def test_from_only():
    assert parse_salary_text("от 250 000 ₽/мес")[0] == 250000


def test_hourly_period():
    result = parse_salary_text("2000 ₽ в час")
    assert result[0] == 2000 and result[2] == "hourly"


def test_rotation_period():
    result = parse_salary_text("260 000 за вахту")
    assert result[2] == "rotation"


def test_no_agreement():
    assert parse_salary_text("По договорённости") is None
    assert parse_salary_text("") is None


def test_k_suffix():
    assert parse_salary_text("от 250к руб.")[0] == 250000


def test_ignores_small_noise_numbers():
    # график 30/60 и дата не должны стать «зарплатой»
    assert parse_salary_text("график 30/60, оплата по договорённости") is None


def test_noise_plus_salary():
    result = parse_salary_text("30/60, жильё бесплатно, ставка 240 000 руб.")
    assert result[0] == 240000
