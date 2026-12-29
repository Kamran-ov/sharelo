"""Runs inside the backend container during scripts/move-rehearsal.sh (ticket 068).

fill: accounts, groups, expenses and payments, invented here.
show: signs in over HTTP with the password and prints what the app shows; the lines must be the
same on the old and on the new server.
"""

import datetime
import hashlib
import io
import json
import os
import sys
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"
HOST = os.environ["ALLOWED_HOSTS"].split(",")[0]
PASSWORD = "rehearsal-battery-staple"
PEOPLE = (("ann@example.test", "Ann"), ("ben@example.test", "Ben"))
EXPENSES = 300


def fill() -> None:
    sys.path.insert(0, os.getcwd())
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sharelo.settings")
    import django

    django.setup()
    from PIL import Image

    from accounts.services import auth
    from ledger.models import Category, Member
    from ledger.services.balances import record_settlement
    from ledger.services.expenses import create_expense, delete_expense
    from ledger.services.groups import create_group, join_group_by_token
    from ledger.services.receipts import add_receipt

    ann, ben = (auth.register(email, PASSWORD, name) for email, name in PEOPLE)
    category = Category.objects.get(name="Groceries")
    for name, currency in (("Home", "EUR"), ("Trip", "USD")):
        group = create_group(ann, name, currency, name == "Home")
        join_group_by_token(group.share_token, "Ben", ben)
        a, b = Member.objects.filter(group=group).order_by("id")
        for n in range(EXPENSES):
            cents = 100 + 37 * n
            half = cents // 2
            row = create_expense(
                group,
                description=f"{name} {n}",
                amount_cents=cents,
                currency=currency,
                date=datetime.date(2026, 1, 1) + datetime.timedelta(days=n),
                category=category,
                payers={(a if n % 3 else b).id: cents},
                splits={a.id: cents - half, b.id: half},
                split_type="equal",
            )
            if n % 50 == 0:
                delete_expense(row)
        record_settlement(group, b, a, 1234, datetime.date(2026, 12, 1))
        # 070: a photo and a PDF; `show` opens them again on the new server.
        picture = io.BytesIO()
        Image.effect_noise((1500, 2000), 40).save(picture, "JPEG")
        for raw in (picture.getvalue(), b"%PDF-1.7\n%%EOF\n"):
            add_receipt(group, row.id, io.BytesIO(raw), len(raw), uuid.uuid4())
    print(f"filled 2 groups with {EXPENSES} expenses each")


class Client:
    """Carries the Secure cookies by hand: this is plain http inside the container."""

    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}

    def call(self, method: str, path: str, body: dict | None = None):
        headers = {
            "Host": HOST,
            "X-Forwarded-Proto": "https",
            "Referer": f"https://{HOST}/",
            "Content-Type": "application/json",
            "Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items()),
            "X-CSRFToken": self.cookies.get("csrftoken", ""),
        }
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(BASE + path, data, headers, method=method)
        with urllib.request.urlopen(request, timeout=60) as response:
            for line in response.headers.get_all("Set-Cookie") or []:
                name, _, value = line.split(";", 1)[0].partition("=")
                self.cookies[name] = value
            raw = response.read()
            kind = response.headers.get("Content-Type", "")
            return json.loads(raw) if kind.startswith("application/json") else raw


def show() -> None:
    for email, name in PEOPLE:
        client = Client()
        client.call("GET", "/api/me")
        me = client.call(
            "POST", "/api/auth/login", {"email": email, "password": PASSWORD}
        )
        if not me["authenticated"]:
            raise SystemExit(f"{name} is not signed in")
        print(f"{name} signed in")
        for group in sorted(client.call("GET", "/api/groups/"), key=lambda g: g["id"]):
            path = f"/api/groups/{group['id']}"
            totals = client.call("GET", f"{path}/expenses/")["summary"]
            nets = client.call("GET", f"{path}/balances/")
            print(
                f"  {group['name']} {group['currency']}: {totals['count']} expenses, "
                f"{totals['total_cents']} cents, my balance {group['my_net_cents']}, "
                f"to pay {json.dumps(nets['transfers'], sort_keys=True)}"
            )
            for row in client.call("GET", f"{path}/expenses/?has_receipt=1")["results"]:
                for r in row["receipts"]:
                    data = client.call(
                        "GET", f"{path}/expenses/{row['id']}/receipts/{r['id']}/"
                    )
                    print(
                        f"    {r['kind']} {len(data)} bytes {hashlib.sha256(data).hexdigest()}"
                    )


{"fill": fill, "show": show}[sys.argv[1]]()
