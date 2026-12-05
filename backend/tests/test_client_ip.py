"""Ticket 025: behind the tunnel every request has cloudflared's REMOTE_ADDR; the throttle must
bucket by CF-Connecting-IP, and only when TRUST_CF_HEADER says the header is Cloudflare's."""

import pytest
from django.contrib.auth import get_user_model
from django.test import RequestFactory
from rest_framework.test import APIClient

from sharelo.net import client_ip

User = get_user_model()
PASSWORD = "correct-horse-battery-staple"
TUNNEL = "172.18.0.5"  # cloudflared's address on the compose network: the same for everyone


def login(client, ip: str, password: str):
    return client.post(
        "/api/auth/login",
        {"email": "ann@example.com", "password": password},
        format="json",
        REMOTE_ADDR=TUNNEL,
        HTTP_CF_CONNECTING_IP=ip,
    )


@pytest.fixture
def ann(db):
    return User.objects.create_user(
        username="ann@example.com", email="ann@example.com", password=PASSWORD
    )


def test_throttle_limits_each_tunnel_client_separately(settings, ann):
    settings.TRUST_CF_HEADER = True
    attempts = [login(APIClient(), "203.0.113.1", "wrong").status_code for _ in range(11)]
    assert attempts[:10] == [401] * 10
    assert attempts[10] == 429

    assert login(APIClient(), "203.0.113.2", PASSWORD).status_code == 200


def test_cf_header_ignored_when_not_trusted(settings, ann):
    settings.TRUST_CF_HEADER = False
    # A client rotating the header must not mint a fresh bucket per request.
    attempts = [login(APIClient(), f"203.0.113.{i}", "wrong").status_code for i in range(11)]
    assert attempts[10] == 429


def request(**meta):
    return RequestFactory().get("/", REMOTE_ADDR=TUNNEL, **meta)


def test_client_ip_uses_cf_header_when_trusted(settings):
    settings.TRUST_CF_HEADER = True
    assert client_ip(request(HTTP_CF_CONNECTING_IP="203.0.113.9")) == "203.0.113.9"


@pytest.mark.parametrize("header", ["not-an-ip", "203.0.113.9:443", ""])
def test_client_ip_falls_back_on_invalid_header(settings, header):
    settings.TRUST_CF_HEADER = True
    assert client_ip(request(HTTP_CF_CONNECTING_IP=header)) == TUNNEL


def test_client_ip_falls_back_when_header_missing(settings):
    settings.TRUST_CF_HEADER = True
    assert client_ip(request()) == TUNNEL


def test_client_ip_accepts_ipv6(settings):
    settings.TRUST_CF_HEADER = True
    assert client_ip(request(HTTP_CF_CONNECTING_IP="2001:db8::1")) == "2001:db8::1"


def test_client_ip_ignores_header_when_not_trusted(settings):
    settings.TRUST_CF_HEADER = False
    assert client_ip(request(HTTP_CF_CONNECTING_IP="203.0.113.9")) == TUNNEL
