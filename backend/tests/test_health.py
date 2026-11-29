"""Ticket 044 class 25: `/api/health` answers before host validation; `?db=1` proves Postgres."""

import pytest
from django.db import OperationalError
from django.test import Client

from sharelo import health


def get(path, host="not-allowed.example", **extra):
    return Client(HTTP_HOST=host, **extra).get(path)


def test_health_answers_whatever_the_host_and_touches_no_database(db, django_assert_num_queries):
    with django_assert_num_queries(0):
        r = get("/api/health")
    assert (r.status_code, r.json()) == (200, {"ok": True})


def test_other_paths_still_refuse_a_host_not_allowed(db):
    assert get("/api/me").status_code == 400


def test_health_with_db_queries_postgres(db, django_assert_num_queries):
    with django_assert_num_queries(2):
        r = get("/api/health?db=1")
    assert (r.status_code, r.json()) == (200, {"ok": True, "db": True})


def test_health_with_db_is_503_when_the_database_fails(db, monkeypatch):
    class Down:
        def cursor(self):
            raise OperationalError("could not connect to server")

    monkeypatch.setattr(health, "connection", Down())
    r = get("/api/health?db=1")
    assert (r.status_code, r.json()) == (503, {"ok": False, "db": False})


def test_health_is_not_redirected_to_https(settings):
    settings.SECURE_SSL_REDIRECT = True
    r = get("/api/health", host="localhost")
    assert r.status_code == 200


def test_https_redirect_still_applies_elsewhere(settings, db):
    settings.SECURE_SSL_REDIRECT = True
    assert get("/api/me", host="localhost").status_code == 301


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_health_only_reads(method):
    r = getattr(Client(), method)("/api/health")
    assert r.status_code == 405


def test_me_names_the_zone_timestamps_are_shown_in(db, settings):
    assert Client().get("/api/me").json()["time_zone"] == settings.TIME_ZONE
    settings.TIME_ZONE = "Europe/Rome"
    assert Client().get("/api/me").json()["time_zone"] == "Europe/Rome"
