"""Recorded Splitwise answers for E2E mode only (`client_for` imports this when `settings.E2E`).

Keys: `e2e-good` works; `e2e-bad` is refused like a wrong key; `e2e-busy` is rate limited for
60 s. The groups are "Casa" (balances that match after import), "Lisbon trip", "Hanoi" (a VND
row no rate source has under E2E: the manual-rate prompt, 049) and "Sofia" (BGN rows and a
Splitwise currency conversion: the preview's "Why it differs", 051).
"""

import copy
import json
from pathlib import Path
from typing import Any

from ledger.errors import LedgerError

FIXTURES = Path(__file__).parent / "e2e_fixtures"
GOOD_KEY = "e2e-good"
BAD_KEY = "e2e-bad"
BUSY_KEY = "e2e-busy"


def _load() -> dict[str, Any]:
    return json.loads((FIXTURES / "splitwise.json").read_text(), parse_float=str)


class E2EFakeClient:
    def __init__(self, api_key: str) -> None:
        key = (api_key or "").strip()
        if not key:
            raise LedgerError("missing_api_key", "send the Splitwise API key")
        self._key = key
        self._data = _load()

    def __repr__(self) -> str:
        return "E2EFakeClient(<key hidden>)"

    def _check(self) -> None:
        if self._key == BUSY_KEY:
            raise LedgerError(
                "splitwise_rate_limited",
                "Splitwise is limiting requests",
                data={"retry_after_seconds": 60},
            )
        if self._key != GOOD_KEY:
            raise LedgerError("splitwise_key_invalid", "Splitwise did not accept this API key")

    def _group(self, group_id: int) -> dict[str, Any]:
        for g in self._data["groups"]:
            if int(g["id"]) == int(group_id):
                return g
        raise LedgerError("splitwise_group_not_found", f"Splitwise answered 404 group {group_id}")

    def get_current_user(self) -> dict[str, Any]:
        self._check()
        return copy.deepcopy(self._data["user"])

    def get_groups(self) -> list[dict[str, Any]]:
        self._check()
        return [{k: v for k, v in g.items() if k != "expenses"} for g in self._data["groups"]]

    def get_group(self, group_id: int) -> dict[str, Any]:
        self._check()
        return {k: v for k, v in copy.deepcopy(self._group(group_id)).items() if k != "expenses"}

    def get_categories(self) -> list[dict[str, Any]]:
        self._check()
        return copy.deepcopy(self._data["categories"])

    def get_expenses(self, group_id: int) -> list[dict[str, Any]]:
        self._check()
        return copy.deepcopy(self._group(group_id)["expenses"])
