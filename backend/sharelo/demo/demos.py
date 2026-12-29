"""Starting, finding and ending demos (085). Schemas are made in `schemas.py`, the invented data in
`household.py`."""

import datetime
import re
import secrets
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from ledger.errors import LedgerError
from sharelo.demo import household, schemas
from sharelo.net import rate_ident

LIFETIME = datetime.timedelta(hours=24)
COOKIE = "sharelo_demo"
COOKIE_PATH = "/demo"
_KEY = re.compile(r"[A-Za-z0-9_-]{43}")
# Public facts the invented household needs: "20 gbp taxi" works.
RATE_DAYS = 400


@dataclass(frozen=True)
class Started:
    key: str
    demo: schemas.Demo


def ends_at(demo: schemas.Demo) -> datetime.datetime:
    return demo.made_at + LIFETIME


def _lives(demo: schemas.Demo, state: str) -> bool:
    return demo.state == state and timezone.now() < ends_at(demo)


def find(key: str | None) -> schemas.Demo | None:
    """The demo a browser's cookie opens, if it has not ended."""
    if not key or not _KEY.fullmatch(key):
        return None
    demo = schemas.find(schemas.name_for(key))
    return demo if demo and _lives(demo, schemas.migration_state()) else None


def _network(ip: str) -> str:
    return salted_hmac("sharelo.demo", rate_ident(ip), algorithm="sha256").hexdigest()[:32]


def _template(state: str) -> str:
    """The household as of today. Made once a day, because making it takes seconds and copying it
    a fraction of one."""
    today = timezone.localdate()
    name = schemas.template_name(today, state)
    if schemas.exists(name):
        return name
    since = today - datetime.timedelta(days=RATE_DAYS)
    rows = {"ledger_category": "is_default", "ledger_exchangerate": f"date >= '{since}'"}
    schemas.copy(schemas.PUBLIC, name, rows)
    with schemas.inside(name):
        household.build(today)
    return name


def start(key: str | None, ip: str) -> Started:
    """This browser's demo, or a new one."""
    if not settings.DEMO_OPEN:
        raise LedgerError("demo_closed", "There is no demo on this server.")
    running = find(key)
    if running is not None:
        assert key is not None
        return Started(key, running)
    clean_up()
    network = _network(ip)
    with transaction.atomic():
        schemas.lock()
        open_now = schemas.demos()
        if (
            len(open_now) >= settings.DEMO_MAX
            or sum(d.network == network for d in open_now) >= settings.DEMO_PER_NETWORK
        ):
            raise LedgerError(
                "demo_full", "Too many demos are open right now. Please try again later."
            )
        state = schemas.migration_state()
        template = _template(state)
        key = secrets.token_urlsafe(32)
        name = schemas.name_for(key)
        schemas.copy(template, name)
        schemas.note(name, timezone.now(), network, state)
    demo = schemas.find(name)
    assert demo is not None
    return Started(key, demo)


def clean_up() -> int:
    """Drops every demo that ended and old days' data; how many demos went."""
    state = schemas.migration_state()
    ended = [d.schema for d in schemas.demos() if not _lives(d, state)]
    today = schemas.template_name(timezone.localdate(), state)
    for name in [*ended, *(t for t in schemas.templates() if t != today)]:
        with transaction.atomic():
            schemas.lock()
            schemas.drop(name)
    return len(ended)


def prepare() -> None:
    """The day's data, before the first visitor asks for it."""
    if not settings.DEMO_OPEN:
        return
    with transaction.atomic():
        schemas.lock()
        _template(schemas.migration_state())


def drop_all() -> None:
    for name in [*(d.schema for d in schemas.demos()), *schemas.templates()]:
        with transaction.atomic():
            schemas.lock()
            schemas.drop(name)
