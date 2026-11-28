import logging
import urllib.request

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10
MAX_BODY = 200


def ping(url: str, suffix: str = "", body: str = "") -> None:
    """healthchecks.io ping (suffix "/start", "" for success, "/fail"). Empty url = no ping.
    A failed ping is logged and never raised: an alert must not fail the job it reports on."""
    if not url:
        return
    data = body[:MAX_BODY].encode()
    try:
        with urllib.request.urlopen(url + suffix, data=data, timeout=TIMEOUT_SECONDS):
            pass
    except Exception as exc:
        logger.warning("healthchecks ping %r failed: %s", suffix or "success", exc)
