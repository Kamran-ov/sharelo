"""096: meals for tests. Claude's answers name our products in words; the kit puts in the number the
product has in the request, as Claude would. A number given as such is sent as it is."""

import json
import uuid
from typing import Any

from tests import ai_kit
from tests.pantry_kit import iso

G500 = {"amount_milli": 500_000, "unit": "g"}
CHOICES = {"people": 2, "meal": "dinner", "minutes": 30, "buy": 0, "language": "en"}


def ing(word: str, line: int | str = 0, size: str = "", unit: str = "none", **over) -> dict:
    """`line`: the name of a product in the pantry, or the number itself."""
    return {"word": word, "line": line, "size": size, "unit": unit, **over}


def meal(title: str, *ingredients: dict, **over) -> dict[str, Any]:
    steps = ["Boil the water.", "Mix everything for 5 minutes."]
    return {"title": title, "minutes": 20, "ingredients": list(ingredients), "steps": steps, **over}


def request_of(claude, n: int = -1) -> dict[str, Any]:
    """What was sent about the pantry."""
    return json.loads(claude.bodies[n]["messages"][0]["content"][0]["text"])


def numbered(meals: list[dict], products: list[dict]) -> list[dict]:
    lines = {p["name"].lower(): p["line"] for p in products}

    def one(i: dict) -> dict:
        return {**i, "line": lines[i["line"].lower()] if isinstance(i["line"], str) else i["line"]}

    return [{**m, "ingredients": [one(i) for i in m["ingredients"]]} for m in meals]


def answers(claude, *rounds: list[dict]) -> None:
    """One list of meals for each coming request; the last one stays."""

    def step(meals: list[dict]):
        def reply(request):
            products = json.loads(json.loads(request.content)["messages"][0]["content"][0]["text"])
            return ai_kit.message({"meals": numbered(meals, products["products"])})

        return reply

    claude.answers(*map(step, rounds))


def url(group, tail: str = "") -> str:
    return f"/api/groups/{group.id}/meals/{tail}"


def ask(client, group, uid: str | None = None, **over):
    body = {"id": uid or str(uuid.uuid4()), **CHOICES, **over}
    return client.post(url(group, "rounds/"), body, format="json")


def ask_twice(client, group, **over) -> dict[str, Any]:
    """As the app does it: once more with the same id when the answer says so."""
    uid = str(uuid.uuid4())
    first = ask(client, group, uid, **over)
    assert first.status_code == 200, first.content
    if not first.json()["round"]["again"]:
        return first.json()
    second = ask(client, group, uid, **over)
    assert second.status_code == 200, second.content
    return second.json()


def read(client, group) -> dict[str, Any]:
    answer = client.get(url(group))
    assert answer.status_code == 200, answer.content
    return answer.json()


def rule(client, group, kind: str, name: str, on: bool = True):
    return client.post(url(group, "rules/"), {"kind": kind, "name": name, "on": on}, format="json")


def titles(shown: dict[str, Any]) -> list[str]:
    return [m["title"] for m in shown["round"]["meals"]]


def results(one: dict[str, Any]) -> dict[str, str]:
    """Claude's word → home, basic, short, kept or missing."""
    return {i["word"]: i["result"] for i in one["ingredients"]}


def favourite(client, group, uid: str, on: bool = True):
    return client.patch(url(group, f"{uid}/"), {"favourite": on}, format="json")


def plan(client, group, meal_uid: str, day: int = 0, uid: str | None = None):
    body = {"id": uid or str(uuid.uuid4()), "meal": meal_uid, "day": iso(day)}
    return client.post(url(group, "plan/"), body, format="json")


def cooked(client, group, meal_uid: str, *used: dict, after: int = 0):
    body = {"after": after, "on": iso(0), "used": list(used)}
    return client.post(url(group, f"{meal_uid}/cooked"), body, format="json")
