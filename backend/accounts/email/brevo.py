"""The only module that talks to Brevo (transactional email HTTP API). Tests stub `urlopen`."""

import json
import urllib.error
import urllib.request

from sharelo.demo import schemas

API_URL = "https://api.brevo.com/v3/smtp/email"
TIMEOUT_SECONDS = 10


class BrevoError(Exception):
    def __init__(self, status: int | None, body: str):
        self.status = status
        self.body = body[:200]
        super().__init__(f"Brevo send failed (status {status}): {self.body}")


def send(
    *, api_key: str, sender: tuple[str, str], to: str, subject: str, text: str, html: str
) -> str:
    """Send one email; returns Brevo's messageId. Any failure raises BrevoError."""
    if schemas.current() is not None:
        raise BrevoError(None, "a demo sends no mail")
    name, address = sender
    payload = {
        "sender": {"name": name, "email": address} if name else {"email": address},
        "to": [{"email": to}],
        "subject": subject,
        "textContent": text,
        "htmlContent": html,
    }
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "api-key": api_key,
            "content-type": "application/json",
            "accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read().decode("utf-8", "replace")
            status = response.status
    except urllib.error.HTTPError as exc:
        raise BrevoError(exc.code, exc.read().decode("utf-8", "replace")) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise BrevoError(None, str(exc)) from exc
    if not 200 <= status < 300:
        raise BrevoError(status, body)
    try:
        return str(json.loads(body)["messageId"])
    except (ValueError, KeyError, TypeError) as exc:
        raise BrevoError(status, body) from exc
