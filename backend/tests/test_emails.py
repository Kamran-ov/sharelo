import re
from pathlib import Path

from accounts.services import emails

TOKENS = Path(__file__).resolve().parents[2] / "docs" / "design" / "tokens.css"
BRAND_TOKENS = {
    "primary": "--brand-primary",
    "text_on_primary": "--text-on-primary",
    "text": "--text",
    "text_muted": "--text-muted",
    "ground": "--surface-ground",
    "card": "--surface-card",
    "border": "--border",
}


class FakeUser:
    email = "ann@example.com"


def light_tokens() -> dict[str, str]:
    root = TOKENS.read_text().split("@media")[0]
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9A-Fa-f]{3,8})", root))


def test_email_brand_colours_match_tokens():
    tokens = light_tokens()
    assert set(emails.BRAND) == set(BRAND_TOKENS)
    for key, token in BRAND_TOKENS.items():
        assert emails.BRAND[key].upper() == tokens[token].upper(), (key, token)


def test_reset_and_verify_emails_have_text_and_html_parts_with_the_link():
    origin = "https://sharelo.example"
    reset = emails.reset_message(FakeUser(), origin, "MQ", "abc-123")
    verify = emails.verify_message(FakeUser(), origin, "signed:token")
    for message, link in (
        (reset, "https://sharelo.example/reset/MQ/abc-123"),
        (verify, "https://sharelo.example/verify/signed:token"),
    ):
        assert message.to == ["ann@example.com"]
        assert link in message.body
        ((html, mime),) = message.alternatives
        assert mime == "text/html"
        assert f'href="{link}"' in html
        assert '<img src="https://sharelo.example/icons/icon-192.png"' in html
        assert emails.BRAND["primary"] in html
        assert "If you didn't ask for this" in message.body


def test_the_logo_file_the_emails_point_at_exists():
    public = Path(__file__).resolve().parents[2] / "frontend" / "public"
    assert (public / emails.LOGO_PATH.lstrip("/")).is_file()
