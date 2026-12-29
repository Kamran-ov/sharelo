"""085: who gets the landing page, its buttons, what a shared link shows, what may be indexed."""

import re

import pytest
from django.test import Client

from accounts.models import OperatorSwitch
from accounts.services import block
from tests.conftest import World

pytestmark = pytest.mark.django_db

LANDING = """<!doctype html><html><head><title>x</title></head><body>LANDING
<!--demo--><button>Try the demo</button><!--/demo-->
<!--sign-up--><a href="/login?new">Create account</a><!--/sign-up-->
<a href="/login">Sign in</a><!--sign-up-->
second place<!--/sign-up--></body></html>"""


@pytest.fixture(autouse=True)
def dist(tmp_path, settings):
    (tmp_path / "index.html").write_text(
        '<!doctype html><html><head><title>sharelo</title></head><body><div id="root">APP</div>'
    )
    (tmp_path / "landing.html").write_text(LANDING)
    (tmp_path / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    settings.FRONTEND_DIST = tmp_path
    settings.WHITENOISE_ROOT = tmp_path
    return tmp_path


def page(client: Client, path: str = "/") -> str:
    r = client.get(path)
    assert r.status_code == 200, (path, r.status_code)
    return r.content.decode()


def test_who_gets_the_landing_page(world: World):
    assert "LANDING" in page(Client())

    invited = Client()
    assert invited.get(f"/api/join/{world.rome.share_token}/").status_code == 200
    assert "LANDING" in page(invited)

    for name, client in (("account", world.login(world.a)), ("guest", world.guest_client())):
        r = client.get("/")
        assert (r.status_code, r["Location"], r.content) == (302, "/groups", b""), name
        assert r["Cache-Control"] == "no-store"
        assert "APP" in page(client, "/groups"), name

    signed_in = world.login(world.c)
    block.block(world.c)
    assert "LANDING" in page(signed_in)


def test_a_demo_does_not_change_who_gets_it(world: World, monkeypatch):
    from sharelo.demo import household
    from tests.demo_kit import Visitor

    monkeypatch.setattr(household, "DAYS", 5)
    visitor = Visitor()
    assert "LANDING" in page(visitor.client)
    assert "APP" in page(visitor.client, "/demo/groups")


def buttons(client: Client | None = None) -> set[str]:
    html = page(client or Client())
    return {b for b in ("Try the demo", "Create account", "Sign in", "second place") if b in html}


def test_buttons_follow_the_switches(world: World, settings):
    every = {"Try the demo", "Create account", "Sign in", "second place"}
    closed = {"Try the demo", "Sign in"}
    assert buttons() == every

    settings.REGISTRATION_OPEN = False
    assert buttons() == closed
    invited = Client()
    invited.get(f"/api/join/{world.rome.share_token}/")
    assert buttons(invited) == every

    settings.REGISTRATION_OPEN = True
    OperatorSwitch.objects.create(name=OperatorSwitch.SIGN_UP_CLOSED, on=True)
    assert buttons() == closed

    settings.DEMO_OPEN = False
    assert buttons() == {"Sign in"}


def test_the_page_brings_the_token_the_demo_needs(settings):
    client = Client(enforce_csrf_checks=True)
    page(client)
    assert client.cookies["csrftoken"].value
    settings.DEMO_OPEN = False
    without = Client()
    page(without)
    assert "csrftoken" not in without.cookies


def test_without_a_landing_page_the_app_opens(dist):
    (dist / "landing.html").unlink()
    assert "APP" in page(Client())


# ---- shared links and search engines ----


def test_only_three_pages_may_be_indexed(world: World):
    client = Client()
    for path in ("/", "/privacy", "/terms"):
        assert "X-Robots-Tag" not in client.get(path), path
    for path in (
        "/login",
        "/groups",
        f"/join/{world.rome.share_token}",
        "/reset/x/y",
        "/privacy/more",
        "/demo",
        "/demo/groups",
        "/demo/api/me",
        "/api/me",
        "/api/about/",
        "/api/health",
        "/api/nothing",
        "/admin/login/",
    ):
        assert client.get(path)["X-Robots-Tag"] == "noindex", path


def test_robots_may_read_every_page_to_see_that(dist):
    text = (dist.parent / dist.name / "robots.txt").read_text()
    assert "Disallow" not in text


def shown(html: str) -> dict[str, str]:
    found = dict(re.findall(r'<meta (?:name|property)="([^"]+)" content="([^"]*)" />', html))
    found["title"] = re.search(r"<title>(.*?)</title>", html)[1]
    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html)
    return found | ({"canonical": canonical[1]} if canonical else {})


def test_titles_and_previews(world: World):
    seen = {p: shown(page(Client(), p)) for p in ("/", "/privacy", "/terms")}
    assert len({s["title"] for s in seen.values()}) == 3
    for path, s in seen.items():
        assert s["og:url"] == s["canonical"] == f"http://testserver{path}"
        assert s["og:image"] == "http://testserver/landing/preview.png"
        assert s["og:title"] == s["title"] and len(s["description"]) > 20

    token = world.rome.share_token
    html = page(Client(), f"/join/{token}")
    joined = shown(html)
    assert joined["og:title"] == "Sharelo" and joined["og:image"]
    assert joined["og:url"] == "http://testserver/"
    # Neither the name of the group nor the key in the address.
    assert "Rome" not in html and token not in html
    assert "canonical" not in joined
