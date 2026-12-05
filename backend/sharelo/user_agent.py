"""The one User-Agent every outbound HTTP call sends (048: Splitwise refuses urllib's default)."""

from django.conf import settings

USER_AGENT_URL = "https://github.com/Kamran-ov/sharelo"


def user_agent() -> str:
    version = (getattr(settings, "SHARELO_COMMIT", "") or "")[:12] or "dev"
    return f"Sharelo/{version} (+{USER_AGENT_URL})"
