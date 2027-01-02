"""What a demo may do (085). Every route and method of the API is in ALLOWED or REFUSED; one that is
in neither is refused, and `tests/test_demo_rules.py` fails until somebody decides.

Routes are written as in `urls.py`, without `api/`.
"""

from ledger.errors import LedgerError
from ledger.models import Group

_INVITE = "Not in the demo: inviting people needs an account."
_RECEIPTS = "Not in the demo: receipts need an account."
_READING = "Not in the demo: reading receipts needs an account."
_MEALS = "Not in the demo: meal ideas need an account."
_IMPORT = "Not in the demo: importing needs an account."
_PUSH = "Not in the demo: notifications need an account."
_REMIND = "Not in the demo: reminders go only to real people."
_PAYMENT = "Not in the demo: payment details need an account."
_ACCOUNT = "Not in the demo: this belongs to a real account."
UNDECIDED = "Not in the demo: this needs an account."

_G = "groups/<int:group_id>/"

REFUSED: dict[str, dict[str, str]] = {
    "auth/register": {"POST": _ACCOUNT},
    "auth/sign-up": {"POST": _ACCOUNT},
    "auth/sign-up/confirm": {"POST": _ACCOUNT},
    "auth/login": {"POST": _ACCOUNT},
    "auth/logout": {"POST": _ACCOUNT},
    "auth/google": {"POST": _ACCOUNT},
    "auth/password-reset": {"POST": _ACCOUNT},
    "auth/password-reset/confirm": {"POST": _ACCOUNT},
    "auth/verify-email/send": {"POST": _ACCOUNT},
    "auth/verify-email/confirm": {"POST": _ACCOUNT},
    "auth/email-change/confirm": {"POST": _ACCOUNT},
    "account/email": {"POST": _ACCOUNT},
    "account/password": {"POST": _ACCOUNT},
    "account/delete": {"GET": _ACCOUNT, "POST": _ACCOUNT},
    "account/payment-details": {"PATCH": _PAYMENT},
    "push/subscriptions": {"POST": _PUSH, "DELETE": _PUSH},
    "join/<str:token>/": {"GET": _INVITE, "POST": _INVITE},
    "join/<str:token>/claim": {"POST": _INVITE},
    _G + "share-link": {"POST": _INVITE},
    _G + "expenses/<int:eid>/receipts/": {"POST": _RECEIPTS},
    _G + "expenses/<int:eid>/receipts/<uuid:public_id>/read": {"POST": _READING},
    _G + "pantry/readings/": {"POST": _READING},
    _G + "meals/rounds/": {"POST": _MEALS},
    _G + "meals/rules/": {"POST": _MEALS},
    _G + "meals/plan/": {"POST": _MEALS},
    _G + "meals/plan/<uuid:uid>/": {"DELETE": _MEALS},
    _G + "meals/<uuid:uid>/": {"PATCH": _MEALS},
    _G + "meals/<uuid:uid>/cooked": {"POST": _MEALS},
    _G + "pantry/readings/<uuid:uid>/confirm": {"POST": _READING},
    "ai/consent": {"POST": _READING, "DELETE": _READING},
    _G + "members/<int:mid>/remind": {"POST": _REMIND},
    _G + "bank-imports/": {"POST": _IMPORT},
    _G + "splitwise-csv/preview": {"POST": _IMPORT},
    _G + "splitwise-csv/import": {"POST": _IMPORT},
    "bank-formats/": {"POST": _IMPORT},
    "bank-formats/sniff": {"POST": _IMPORT},
    "bank-formats/preview": {"POST": _IMPORT},
    "bank-formats/<int:format_id>/": {"PATCH": _IMPORT, "DELETE": _IMPORT},
    "bank-formats/<int:format_id>/remap": {"POST": _IMPORT},
    "splitwise/groups/": {"POST": _IMPORT},
    "splitwise/stats/": {"POST": _IMPORT},
    "splitwise/preview/": {"POST": _IMPORT},
    "splitwise/import/": {"POST": _IMPORT},
    "splitwise/people/": {"GET": _IMPORT},
    "schema/": {"GET": UNDECIDED},
    "docs/": {"GET": UNDECIDED},
}

ALLOWED: dict[str, str] = {
    "me": "GET",
    "about/": "GET",
    "notifications": "GET PATCH",
    "account/export": "GET",
    "account/payment-details": "GET",
    "account/own-names/": "GET POST",
    "account/own-names/<int:name_id>/": "DELETE",
    "bank-formats/": "GET",
    "categories/": "GET POST",
    "categories/<int:cid>/": "PATCH",
    "categories/<int:cid>/merge/": "GET POST",
    "groups/": "GET POST",
    "home/analytics/": "GET",
    "home/analytics/look-ahead/": "GET",
    "home/analytics/people/": "GET",
    "home/analytics/people/export/": "GET",
    "home/analytics/trip/<int:group_id>/": "GET",
    "home/analytics/year/": "GET",
    "home/analytics/year/export/": "GET",
    "home/expenses/": "GET",
    "home/expenses/export/": "GET",
    "trips/compare/": "GET",
    _G: "GET PATCH",
    _G + "analytics/": "GET",
    _G + "analytics/look-ahead/": "GET",
    _G + "analytics/people/": "GET",
    _G + "analytics/people/export/": "GET",
    _G + "analytics/year/": "GET",
    _G + "analytics/year/export/": "GET",
    _G + "balances/": "GET",
    _G + "bank-imports/<int:batch_id>/": "GET",
    _G + "bank-rows/": "GET",
    _G + "bank-rows/<int:row_id>/link": "POST",
    _G + "bank-rows/<int:row_id>/link-targets": "GET",
    _G + "bank-rows/<int:row_id>/merge": "POST",
    _G + "bank-rows/<int:row_id>/resolve": "POST",
    _G + "bank-rows/<int:row_id>/split": "POST",
    _G + "bank-rows/<int:row_id>/undo": "POST",
    _G + "bank-rows/drafts": "POST",
    _G + "bank-rows/resolve-chosen": "POST",
    _G + "bank-rows/resolve-suggested": "POST",
    _G + "budgets/": "GET POST",
    _G + "budgets/<int:bid>/": "PATCH DELETE",
    _G + "budgets/status/": "GET",
    _G + "budgets/suggestion/": "GET",
    _G + "category-defaults/": "GET PUT",
    _G + "descriptions/": "GET",
    _G + "expenses/": "GET POST",
    _G + "expenses/<int:eid>/": "PATCH DELETE",
    _G + "expenses/<int:eid>/receipts/<uuid:public_id>/": "GET DELETE",
    _G + "expenses/bulk/": "POST",
    _G + "expenses/by-client-id/<uuid:client_id>/": "DELETE",
    _G + "expenses/export/": "GET",
    _G + "hide": "POST",
    _G + "leave": "POST",
    _G + "link": "POST",
    _G + "make-main": "POST",
    _G + "members/": "POST",
    _G + "members/<int:mid>/end-access": "POST",
    _G + "members/<int:mid>/restore-access": "POST",
    _G + "merchants/": "GET",
    _G + "merchants/<int:merchant_id>/": "DELETE",
    _G + "merchants/<int:merchant_id>/make-rule": "POST",
    _G + "move-to-home": "POST",
    _G + "pay/<int:mid>/": "GET",
    _G + "pay/<int:mid>/paid": "POST",
    _G + "rate/": "GET",
    _G + "recurring/": "GET POST",
    _G + "recurring/<int:rid>/": "PATCH DELETE",
    _G + "recurring/<int:rid>/pause": "POST",
    _G + "recurring/<int:rid>/resume": "POST",
    _G + "recurring/<int:rid>/skip": "POST",
    _G + "recurring/status/": "GET",
    _G + "recurring/upcoming/": "GET",
    _G + "settlements/": "GET POST",
    _G + "settlements/<int:sid>/": "DELETE",
    _G + "shop-rules/": "GET POST",
    _G + "meals/": "GET",
    _G + "pantry/": "GET",
    _G + "shopping/": "GET",
    _G + "shopping/changes/": "POST",
    _G + "shopping/suggestions/": "GET",
    _G + "shop-rules/<int:rule_id>/": "PATCH DELETE",
    _G + "subscriptions/": "GET POST",
    _G + "subscriptions/<int:aid>/dismiss": "POST",
    _G + "subscriptions/<int:did>/": "DELETE",
    _G + "summary/": "GET",
    _G + "trip/": "GET PATCH",
    _G + "trip/budgets/": "POST",
    _G + "trip/budgets/<int:tid>/": "PATCH DELETE",
    _G + "trip/summary/": "GET",
}


def sentence(method: str, route: str) -> str | None:
    """Why this is refused; None = allowed. HEAD and OPTIONS read nothing a GET would not."""
    method = "GET" if method in ("HEAD", "OPTIONS") else method
    if method in ALLOWED.get(route, "").split():
        return None
    return REFUSED.get(route, {}).get(method, UNDECIDED)


def _is_outside(kwargs: dict, profile_id: int) -> bool:
    """A group that is not the visitor's, or a share link of none: 404 comes before "not in the
    demo", as everywhere (067)."""
    if "group_id" in kwargs:
        mine = Group.objects.filter(pk=kwargs["group_id"], members__profile_id=profile_id)
        return not mine.exists()
    if "token" in kwargs:
        return not Group.objects.filter(share_token=kwargs["token"]).exists()
    return False


def check(method: str, route: str, kwargs: dict, profile_id: int) -> None:
    said = sentence(method, route)
    if said is None:
        return
    if _is_outside(kwargs, profile_id):
        raise LedgerError("not_found")
    raise LedgerError("demo_blocked", said)
