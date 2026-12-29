"""The Splitwise API import page (046): the only writer of that route. Plan: docs/specs/046.md.

Two rules carry its safety:

- **Balances before writing.** `preview` compares what the target group WILL hold (rows it
  already holds with this Splitwise group's ids plus the rows about to be created) with
  Splitwise's own balances; any difference, or no balance in the target currency to compare,
  refuses. `import_group` re-runs every refusal with the real member ids and checks the
  database again after writing.
- **No network inside a transaction.** `import_group` fetches Splitwise into memory first;
  only then does it open the one transaction that creates or locks the group and writes.

The API key never reaches this module: callers pass a client built for one request.
"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from django.db import IntegrityError, transaction

from accounts.models import Profile
from accounts.services import limits
from accounts.services.access import require_confirmed
from ledger.errors import LedgerError
from ledger.models import (
    Category,
    Expense,
    Group,
    ImportBatch,
    Member,
    Settlement,
    Source,
)
from ledger.services import groups, rates

from . import importer, person_map, rates_needed
from .client import SplitwiseClient
from .csv_mapper import ID_PREFIX as CSV_ID_PREFIX
from .mapper import (
    MappedExpense,
    MappedSettlement,
    Skipped,
    is_conversion,
    parse_cents,
    rome_date,
    row_currency_day,
)

SOURCE = Source.SPLITWISE
ME = "me"
NEW = "new"
IGNORE = "ignore"
NAME_MAX = 100
PREVIEW_ROWS = 20
NON_GROUP_ID = 0
_CURRENCY = re.compile(r"^[A-Z]{3}$")

PersonChoice = int | str | person_map.Account


# ---- list and stats ----


def _sw_name(user: Mapping[str, Any]) -> str:
    return importer._user_name(user)


def _my_group_ids(profile: Profile) -> set[int]:
    return set(Member.objects.filter(profile=profile).values_list("group_id", flat=True))


def list_groups(client: SplitwiseClient, profile: Profile) -> dict[str, Any]:
    me = client.get_current_user()
    sw_groups = [g for g in client.get_groups() if int(g.get("id") or 0) != NON_GROUP_ID]
    mine = _my_group_ids(profile)
    batches = (
        ImportBatch.objects.filter(
            source=SOURCE, splitwise_group_id__in=[int(g["id"]) for g in sw_groups]
        )
        .values_list("splitwise_group_id", "group_id", "group__name")
        .order_by("group_id")
        .distinct()
    )
    into: dict[int, dict[int, str]] = {}
    elsewhere: set[int] = set()
    for sw_id, group_id, name in batches:
        if group_id in mine:
            into.setdefault(sw_id, {})[group_id] = name
        else:
            elsewhere.add(sw_id)
    rows = []
    for g in sw_groups:
        sw_id = int(g["id"])
        rows.append(
            {
                "id": sw_id,
                "name": str(g.get("name") or ""),
                "members": [
                    {"id": int(m["id"]), "name": _sw_name(m)} for m in g.get("members") or []
                ],
                "imported_into": [
                    {"group_id": gid, "name": name} for gid, name in into.get(sw_id, {}).items()
                ],
                "imported_elsewhere": sw_id in elsewhere,
            }
        )
    return {"me": {"id": int(me["id"]), "name": _sw_name(me)}, "groups": rows}


@dataclass(frozen=True)
class Person:
    sw_user_id: int
    name: str
    has_amounts: bool
    is_me: bool


def _shares_nonzero(entry: Mapping[str, Any]) -> bool:
    return any(parse_cents(entry.get(k) or "0") != 0 for k in ("paid_share", "owed_share"))


def people_of(fetched: importer.Fetched, me_sw_id: int) -> list[Person]:
    """Every Splitwise user of the group: its members, then anyone who appears only in live
    rows (someone who left keeps their name on the row, 019's `_unmapped_users` rule)."""
    members = fetched.sw_group.get("members") or []
    names: dict[int, str] = {int(m["id"]): _sw_name(m) for m in members}
    with_amounts: set[int] = set()
    for raw in fetched.raw_expenses:
        if raw.get("deleted_at"):
            continue
        for entry in raw.get("users") or []:
            user_id = int(entry.get("user_id") or entry["user"]["id"])
            if user_id not in names:
                names[user_id] = _sw_name(entry.get("user") or {})
            if _shares_nonzero(entry):
                with_amounts.add(user_id)
    return [Person(uid, names[uid], uid in with_amounts, uid == me_sw_id) for uid in sorted(names)]


def _suggest_currency(counts: Counter, default: str | None) -> str:
    if not counts:
        return default or "EUR"
    top = max(counts.values())
    tied = sorted(c for c, n in counts.items() if n == top)
    if default in tied:
        return default
    return tied[0]


def group_stats(client: SplitwiseClient, sw_group_id: int) -> dict[str, Any]:
    me = client.get_current_user()
    sw_group = client.get_group(sw_group_id)
    raw = client.get_expenses(sw_group_id)
    fetched = importer.Fetched(sw_group_id, sw_group, [], raw)
    live = [r for r in raw if not r.get("deleted_at")]
    dates = [rome_date(r.get("date"))[0] for r in live]
    currencies = Counter(str(r.get("currency_code") or "") for r in live)
    default = me.get("default_currency")
    return {
        "id": sw_group_id,
        "expenses": sum(1 for r in live if not r.get("payment")),
        "payments": sum(1 for r in live if r.get("payment")),
        "deleted": len(raw) - len(live),
        "first_date": min(dates) if dates else None,
        "last_date": max(dates) if dates else None,
        "currencies": dict(sorted(currencies.items())),
        "suggested_currency": _suggest_currency(currencies, default),
        "people": [p.__dict__ for p in people_of(fetched, int(me["id"]))],
    }


# ---- target and people ----


@dataclass(frozen=True)
class Target:
    group: Group | None  # None = a new group, created by the import
    name: str
    currency: str

    @property
    def is_new(self) -> bool:
        return self.group is None


def parse_target(profile: Profile, raw: Any) -> Target:
    if not isinstance(raw, Mapping) or len(raw) != 1 or not ({"group_id", "new"} & set(raw)):
        raise LedgerError(
            "invalid_request", 'target is {"group_id": n} or {"new": {name, currency}}'
        )
    if "group_id" in raw:
        group_id = raw["group_id"]
        if isinstance(group_id, bool) or not isinstance(group_id, int):
            raise LedgerError("invalid_request", "target.group_id must be an integer")
        # The same answer as GroupScopedView: a group you are not in does not exist for you.
        group = Group.objects.filter(pk=group_id, members__profile=profile).first()
        if group is None:
            raise LedgerError("not_found")
        return Target(group, group.name, group.currency)
    new = raw["new"]
    if not isinstance(new, Mapping):
        raise LedgerError("invalid_request", "target.new must be an object")
    name = new.get("name")
    currency = new.get("currency")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= NAME_MAX:
        raise LedgerError("invalid_request", "target.new.name has 1 to 100 characters")
    if not isinstance(currency, str) or not _CURRENCY.match(currency):
        raise LedgerError("invalid_request", "target.new.currency is a three-letter code")
    return Target(None, name.strip(), currency)


def parse_people(raw: Any) -> dict[int, PersonChoice]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise LedgerError("invalid_request", "people must be a JSON object")
    out: dict[int, PersonChoice] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not key.isascii() or not key.isdigit():
            raise LedgerError("invalid_request", f"people: {key!r} is not a Splitwise user id")
        account = person_map.parse_account(value, f"people: {key}")
        if account is not None:
            out[int(key)] = account
            continue
        ok = value in (ME, NEW, IGNORE) or (isinstance(value, int) and not isinstance(value, bool))
        if not ok:
            raise LedgerError(
                "invalid_request",
                f"people: {key}: expected a member id, {{\"profile\": <id>}}, 'me', 'new' or "
                "'ignore'",
            )
        out[int(key)] = value
    return out


@dataclass
class Resolved:
    user_map: dict[int, int] = field(default_factory=dict)
    names: dict[int, str] = field(default_factory=dict)
    new_people: list[tuple[int, str]] = field(default_factory=list)  # (sw user id, name)
    # 050: accounts to add as members, (sw user id, profile id), by Splitwise user id.
    new_accounts: list[tuple[int, int]] = field(default_factory=list)


# ---- preview ----


@dataclass
class Preview:
    target: Target
    sw_group_name: str = ""
    refusal_code: str | None = None
    refusal: str | None = None
    refusal_data: dict[str, Any] | None = None
    result: importer.ImportResult | None = None
    balances: list[importer.BalanceRow] = field(default_factory=list)
    other_route_present: bool = False
    errors: list[tuple[int, str, str]] = field(default_factory=list)
    resolved: Resolved = field(default_factory=Resolved)
    currency_by_sw_id: dict[int, str] = field(default_factory=dict)
    adjustments: list = field(default_factory=list)
    # 049: rates the import still lacks (blocking), and a trip currency's days Home will lack
    # (reported only); `manual` is the typed overlay on the needed days.
    rates_missing: list[rates_needed.MissingRates] = field(default_factory=list)
    home_rates_missing: list[rates_needed.MissingRates] = field(default_factory=list)
    manual: dict = field(default_factory=dict)
    # 051: why a `not_compared` line differs, by (currency, member id); absent = nothing shown.
    explanations: dict[tuple[str, int], "Explanation"] = field(default_factory=dict)
    # 053: the fetched rows by Splitwise id, so the desktop table can show a skipped row's
    # date, text and cost (a `Skipped` carries only its id and reason).
    raw_by_sw_id: dict[int, dict[str, Any]] = field(default_factory=dict)

    def refuse(self, code: str, message: str, data: dict[str, Any] | None = None) -> None:
        if self.refusal_code is None:
            self.refusal_code, self.refusal, self.refusal_data = code, message, data

    @property
    def to_create(self) -> list[MappedExpense | MappedSettlement]:
        return self.result.to_write if self.result is not None else []

    @property
    def can_import(self) -> bool:
        return self.result is not None and self.refusal_code is None

    @property
    def nothing_new(self) -> bool:
        return self.can_import and not self.to_create


def _resolve(
    target: Target,
    me: Member | None,
    profile: Profile,
    persons: list[Person],
    people: Mapping[int, PersonChoice],
    preview: Preview,
) -> None:
    """Fills `preview.resolved`. Temporary ids for `me` in a new group, every account to add
    and every `new` person follow creation order (me, then accounts, then new people, each by
    Splitwise user id), so every order-dependent rounding rule gives the same cents with the
    real ids (plan 046 §4, 050 §2). An account the importer may not choose raises."""
    known = {p.sw_user_id: p for p in persons}
    unknown = sorted(set(people) - set(known))
    if unknown:
        raise LedgerError("invalid_request", f"not a person in this Splitwise group: {unknown[0]}")
    for choice in people.values():
        if isinstance(choice, person_map.Account):
            person_map.check_account(profile, choice)
    unmapped = [
        p.name for p in persons if p.has_amounts and people.get(p.sw_user_id, IGNORE) == IGNORE
    ]
    if unmapped:
        preview.refuse("unmapped_person", f"Match every person with amounts: {', '.join(unmapped)}")
        return
    if target.group is not None:
        rows = Member.objects.filter(group=target.group).values_list(
            "id", "display_name", "profile_id"
        )
        members = {mid: name for mid, name, _ in rows}
        by_profile = {pid: mid for mid, _, pid in rows if pid is not None}
        me_id = me.pk if me is not None else None
        next_id = max(members, default=0) + 1
    else:
        me_id = 1
        members = {me_id: profile.display_name}
        by_profile = {profile.pk: me_id}
        next_id = 2
    taken = {name.casefold() for name in members.values()}
    res = preview.resolved
    chosen: list[int] = []
    to_add: list[tuple[int, int]] = []
    for p in persons:
        choice = people.get(p.sw_user_id, IGNORE)
        if choice == IGNORE or choice == NEW:
            continue
        if isinstance(choice, person_map.Account):
            if choice.profile_id not in by_profile:
                to_add.append((p.sw_user_id, choice.profile_id))
                continue
            member_id = by_profile[choice.profile_id]
        else:
            member_id = me_id if choice == ME else choice
        if member_id not in members:
            preview.refuse("member_not_in_group", f"member {choice} is not in this group")
            return
        chosen.append(member_id)
        res.user_map[p.sw_user_id] = member_id
        res.names[member_id] = members[member_id]
    if len(set(chosen)) != len(chosen):
        preview.refuse("map_not_one_to_one", "two Splitwise people are matched to one member")
        return
    if len({pid for _, pid in to_add}) != len(to_add):
        preview.refuse("map_not_one_to_one", "two Splitwise people are matched to one account")
        return
    display = dict(
        Profile.objects.filter(pk__in=[pid for _, pid in to_add]).values_list("pk", "display_name")
    )
    for sw_user_id, pid in to_add:
        name = display[pid].strip()
        if name.casefold() in taken:
            preview.refuse(
                "name_taken",
                f"{name} is already a member of this group: match {known[sw_user_id].name} to "
                "that member instead",
            )
            return
        taken.add(name.casefold())
        res.user_map[sw_user_id] = next_id
        res.names[next_id] = name
        res.new_accounts.append((sw_user_id, pid))
        next_id += 1
    for p in persons:
        if people.get(p.sw_user_id) != NEW:
            continue
        name = p.name.strip()[:NAME_MAX]
        if not name:
            preview.refuse("invalid_display_name", f"Splitwise user {p.sw_user_id} has no name")
            return
        if name.casefold() in taken:
            preview.refuse(
                "name_taken",
                f"{name} is already a member of this group: match {name} to that member "
                "instead of adding a new person",
            )
            return
        taken.add(name.casefold())
        res.user_map[p.sw_user_id] = next_id
        res.names[next_id] = name
        res.new_people.append((p.sw_user_id, name))
        next_id += 1


def _held_elsewhere(preview: Preview, existing: Mapping[str, int], profile: Profile) -> None:
    target_id = preview.target.group.pk if preview.target.group is not None else None
    others = sorted({gid for gid in existing.values() if gid != target_id})
    if not others:
        return
    mine = Group.objects.filter(pk__in=others, members__profile=profile).order_by("pk").first()
    if mine is not None:
        preview.refuse(
            "rows_in_other_group",
            f"Already imported into {mine.name}. Choose {mine.name} as the target to see what "
            "is new.",
            {"imported_into": {"group_id": mine.pk, "name": mine.name}},
        )
    else:
        # Someone else's group: never name it.
        preview.refuse(
            "rows_in_other_group",
            "Another Sharelo group already holds rows of this Splitwise group, so importing "
            "them here would count them twice.",
        )


def _csv_present(group: Group | None) -> bool:
    if group is None:
        return False
    return any(
        model.all_objects.filter(
            group=group, source=SOURCE, external_id__startswith=CSV_ID_PREFIX
        ).exists()
        for model in (Expense, Settlement)
    )


def _not_comparable(sw_group: Mapping[str, Any], currency: str) -> list[str]:
    """Currencies of Splitwise's non-zero balances when none of them is `currency`; else []."""
    nonzero: set[str] = set()
    for m in sw_group.get("members") or []:
        for entry in m.get("balance") or []:
            if importer.parse_signed_cents(entry.get("amount") or "0") != 0:
                nonzero.add(str(entry.get("currency_code")))
    if not nonzero or currency in nonzero:
        return []
    return sorted(nonzero)


def evaluate(
    fetched: importer.Fetched,
    profile: Profile,
    target: Target,
    me: Member | None,
    people: Mapping[int, PersonChoice],
    *,
    accept_other_route: bool,
    me_sw_id: int,
    manual_entries: list[rates_needed.ManualEntry] | None = None,
    explain: bool = False,
) -> Preview:
    """Every check of the plan's §4 step 2, in its order; reads only. `explain` (the preview
    only, never the import) adds why each foreign line differs (051 §3)."""
    preview = Preview(target=target, sw_group_name=str(fetched.sw_group.get("name") or ""))
    preview.raw_by_sw_id = {
        int(raw["id"]): raw for raw in fetched.raw_expenses if str(raw.get("id", "")).isdigit()
    }
    persons = people_of(fetched, me_sw_id)
    _resolve(target, me, profile, persons, people, preview)
    if preview.refusal_code is not None:
        return preview
    res = preview.resolved
    needed = rates_needed.needed_days(importer.rate_pairs(fetched), target.currency)
    preview.manual = rates_needed.overlay(needed, manual_entries or [])
    preview.home_rates_missing = rates_needed.missing(needed.for_home, preview.manual)
    preview.rates_missing = rates_needed.missing(needed.for_import, preview.manual)
    if preview.rates_missing:
        preview.refuse(
            "rates_missing",
            rates_needed.message(preview.rates_missing),
            {"missing": [m.data() for m in preview.rates_missing]},
        )
        return preview
    prepared = importer.map_fetched(
        fetched, currency=target.currency, user_map=res.user_map, manual=preview.manual
    )
    result = prepared.result
    if result.unmapped_users:
        preview.refuse(
            "unmapped_person",
            "Match every person with amounts: " + ", ".join(n for _, n in result.unmapped_users),
        )
        return preview
    preview.result = result
    if result.errors:
        preview.errors = result.errors
        preview.refuse(
            "bad_splitwise_rows",
            f"{len(result.errors)} Splitwise row(s) cannot be imported: "
            + "; ".join(f"{sw_id}: {msg or code}" for sw_id, code, msg in result.errors[:5]),
        )
        return preview

    existing = importer._existing([r.external_id for r in result.to_write])
    _held_elsewhere(preview, existing, profile)
    preview.currency_by_sw_id = {r.sw_id: r.sw_currency for r in result.to_write}
    preview.adjustments = result.adjustments
    result.rows = [
        Skipped(r.sw_id, "existing")
        if not isinstance(r, Skipped) and r.external_id in existing
        else r
        for r in result.rows
    ]

    preview.other_route_present = _csv_present(target.group)
    if preview.other_route_present and not accept_other_route:
        preview.refuse(
            "csv_import_present",
            "This group already holds this Splitwise history imported from a CSV export. "
            "Importing with the API key too counts every expense twice.",
        )

    preview.balances = importer.planned_balance_rows(
        target.currency,
        res.names,
        fetched.sw_group,
        preview.currency_by_sw_id,
        preview.adjustments,
        res.user_map,
        held=target.group,
        pending=result.to_write,
    )
    if explain:
        preview.explanations = explain_foreign(
            fetched,
            preview.balances,
            currency=target.currency,
            user_map=res.user_map,
            held=target.group,
            candidate_ids=[str(i) for i in preview.currency_by_sw_id],
            pending=result.to_write,
            existing=existing,
            profile=profile,
            manual=preview.manual,
        )
    diffs = [b for b in preview.balances if b.status == "diff"]
    if diffs:
        preview.refuse(
            "balance_mismatch",
            "Balances differ for "
            + "; ".join(
                f"{b.name}: Splitwise {importer._signed(b.splitwise_cents)} {b.currency}, after "
                f"import {importer._signed(b.ours_cents)}"
                for b in diffs
            ),
        )
    others = _not_comparable(fetched.sw_group, target.currency)
    if others:
        preview.refuse(
            "balance_not_comparable",
            f"Splitwise keeps this group's balances in {', '.join(others)}; choose "
            f"{others[0]} as the group currency so the import can be checked.",
        )
    if target.is_new and not result.to_write:
        preview.refuse("nothing_to_import", "This Splitwise group has nothing to import.")
    try:
        if res.new_accounts:
            require_confirmed(profile)
        new_people = [*res.new_accounts, *res.new_people]
        limits.check_import(target.group, profile, len(result.to_write), new_people)
    except LedgerError as exc:
        preview.refuse(exc.code, exc.message, exc.data)
    return preview


# ---- why a foreign balance differs (051 §3) ----

WHY_HELD_ELSEWHERE = "held_elsewhere"
WHY_DELETED_HERE = "deleted_here"
WHY_CONVERSION = "conversion"


@dataclass(frozen=True)
class ExplainRow:
    """A Splitwise row listed next to a difference. `own_cents` is the member's paid − owed in
    the row's own currency; `x_cents` the part of it in the line's currency X, None when the row
    is in another currency (a conversion): Splitwise gives no X amount for it."""

    sw_id: int
    date: Any
    description: str
    currency_code: str
    cost_cents: int
    own_cents: int
    x_cents: int | None
    why: str
    held_by: dict[str, Any] | None = None


@dataclass(frozen=True)
class Explanation:
    """`shown_diff_cents` and `rates_cents` in the group currency, the rest in X:
    Σ x_cents + unexplained_cents == in_currency_cents and
    shown_diff_cents == rates_cents − ref(in_currency_cents)."""

    shown_diff_cents: int
    in_currency_cents: int
    rates_cents: int
    unexplained_cents: int
    rows: list[ExplainRow]


def _member_nets(raw: Mapping[str, Any], user_map: Mapping[int, int]) -> dict[int, int]:
    """Splitwise's own paid − owed per our member, unconverted; only members it touches."""
    nets: dict[int, int] = {}
    for entry in raw.get("users") or []:
        user_id = int(entry.get("user_id") or entry["user"]["id"])
        paid = parse_cents(entry.get("paid_share") or "0")
        owed = parse_cents(entry.get("owed_share") or "0")
        if user_id in user_map and (paid or owed):
            member = user_map[user_id]
            nets[member] = nets.get(member, 0) + paid - owed
    return nets


def _held_live(group: Group | None, ids: list[str]) -> set[str]:
    """The ids `importer._imported_nets` counts: this group's live Splitwise rows."""
    if group is None:
        return set()
    out: set[str] = set()
    for model in (Expense, Settlement):
        rows = model.objects.filter(group=group, source=SOURCE, external_id__in=ids)
        out.update(rows.values_list("external_id", flat=True))
    return out


def explain_foreign(
    fetched: importer.Fetched,
    balances: list[importer.BalanceRow],
    *,
    currency: str,
    user_map: Mapping[int, int],
    held: Group | None,
    candidate_ids: list[str],
    pending: list[MappedExpense | MappedSettlement],
    existing: Mapping[str, int],
    profile: Profile,
    manual: Any,
) -> dict[tuple[str, int], Explanation]:
    """Per `not_compared` line whose shown difference is not 0, its exact decomposition (plan
    051 §3(b)). Reads only and never refuses: a line it cannot price is left unexplained."""
    target_id = held.pk if held is not None else None
    will_hold = _held_live(held, candidate_ids) | {r.external_id for r in pending}
    live = []  # (raw, Rome date, currency, member nets): rows that move a balance at all
    for raw in fetched.raw_expenses:
        if row_currency_day(raw) is None:  # deleted, zero cost: in neither balance
            continue
        live.append((raw, rome_date(raw.get("date"))[0], str(raw["currency_code"])))
    nets = {str(raw["id"]): _member_nets(raw, user_map) for raw, _, _ in live}
    latest: dict[str, Any] = {}
    for _, day, code in live:
        if code not in latest or day > latest[code]:
            latest[code] = day
    others = sorted({g for g in existing.values() if g != target_id})
    mine = dict(
        Group.objects.filter(pk__in=others, members__profile=profile).values_list("pk", "name")
    )

    out: dict[tuple[str, int], Explanation] = {}
    for b in balances:
        if b.status != "not_compared" or b.member_id is None or b.currency not in latest:
            continue
        x, m = b.currency, b.member_id
        try:
            ref_rate = rates.rate(latest[x], x, currency, manual)
        except LedgerError:
            continue

        def ref(cents: int, ref_rate=ref_rate) -> int:
            return rates.convert_with_rate(cents, ref_rate)

        shown = b.ours_cents - ref(b.splitwise_cents)
        if shown == 0:
            continue
        ours_original = 0
        rows: list[ExplainRow] = []
        for raw, day, code in live:
            ext = str(raw["id"])
            own = nets[ext].get(m)
            if own is None:
                continue
            why: str | None = None
            held_by = None
            if code == x:
                if ext in will_hold:
                    ours_original += own
                    continue
                holder = existing.get(ext)
                if holder is None:
                    continue
                if holder == target_id:  # held here but deleted: `_imported_nets` skips it
                    why = WHY_DELETED_HERE
                else:
                    why = WHY_HELD_ELSEWHERE
                    if holder in mine:  # someone else's group is never named
                        held_by = {"group_id": holder, "name": mine[holder]}
            elif is_conversion(raw) and ext in will_hold:
                why = WHY_CONVERSION
            if why is None:
                continue
            rows.append(
                ExplainRow(
                    sw_id=int(raw["id"]),
                    date=day,
                    description=str(raw.get("description") or ""),
                    currency_code=code,
                    cost_cents=parse_cents(raw.get("cost")),
                    own_cents=own,
                    x_cents=own if code == x else None,
                    why=why,
                    held_by=held_by,
                )
            )
        rows.sort(key=lambda r: (r.date, r.sw_id))
        in_currency = b.splitwise_cents - ours_original
        listed = sum(r.x_cents for r in rows if r.x_cents is not None)
        unexplained = in_currency - listed
        rates_cents = shown + ref(in_currency)
        # The two identities the page's lines rely on; a break is a bug, never a refusal.
        if listed + unexplained != in_currency or shown != rates_cents - ref(in_currency):
            raise AssertionError(f"051 explanation does not add up for {x} member {m}")
        out[(x, m)] = Explanation(shown, in_currency, rates_cents, unexplained, rows)
    return out


def _me_in(group: Group | None, profile: Profile) -> Member | None:
    if group is None:
        return None
    return Member.objects.filter(group=group, profile=profile).first()


def preview(
    client: SplitwiseClient,
    profile: Profile,
    sw_group_id: int,
    target_raw: Any,
    people_raw: Any,
    *,
    accept_other_route: bool = False,
    manual_raw: Any = None,
) -> Preview:
    target = parse_target(profile, target_raw)
    people = parse_people(people_raw)
    manual_entries = rates_needed.parse_manual_rates(manual_raw)
    me_sw_id = int(client.get_current_user()["id"])
    fetched = importer.fetch(client, sw_group_id)
    _fill_rates(fetched, target.currency)
    return evaluate(
        fetched,
        profile,
        target,
        _me_in(target.group, profile),
        people,
        accept_other_route=accept_other_route,
        me_sw_id=me_sw_id,
        manual_entries=manual_entries,
        explain=True,
    )


def _fill_rates(fetched: importer.Fetched, currency: str) -> None:
    """049: network, before any transaction, under the request's rate budget."""
    needed = rates_needed.needed_days(importer.rate_pairs(fetched), currency)
    rates_needed.ensure_all(needed, rates_needed.request_deadline())


# ---- import ----


@dataclass
class ImportOutcome:
    group: Group
    batch: ImportBatch
    created_expenses: int
    created_payments: int
    skipped: int
    adjusted: int
    members_created: list[Member]
    accounts_added: list[Member] = field(default_factory=list)


def import_group(
    client: SplitwiseClient,
    profile: Profile,
    sw_group_id: int,
    target_raw: Any,
    people_raw: Any,
    *,
    accept_other_route: bool = False,
    manual_raw: Any = None,
) -> ImportOutcome:
    target = parse_target(profile, target_raw)
    people = parse_people(people_raw)
    manual_entries = rates_needed.parse_manual_rates(manual_raw)
    # Phase 1, outside any transaction: every Splitwise page into memory, then the missing
    # rates (049). A 429 or a dropped connection here leaves nothing to roll back.
    me_sw_id = int(client.get_current_user()["id"])
    fetched = importer.fetch(client, sw_group_id)
    _fill_rates(fetched, target.currency)
    # Validate once with temporary ids so a refusal never creates a group or a person.
    first = evaluate(
        fetched,
        profile,
        target,
        _me_in(target.group, profile),
        people,
        accept_other_route=accept_other_route,
        me_sw_id=me_sw_id,
        manual_entries=manual_entries,
    )
    if first.refusal_code is not None:
        raise LedgerError(first.refusal_code, first.refusal or "", first.refusal_data)

    # Phase 2: one transaction, no network.
    try:
        with transaction.atomic():
            if target.group is not None:
                group = Group.objects.select_for_update().get(pk=target.group.pk)
            else:
                group = groups.create_group(profile, target.name, target.currency)
            me = Member.objects.get(group=group, profile=profile)
            # Accounts first, then placeholders: the order of the temporary ids.
            added = [
                groups.add_profile_member(group, Profile.objects.get(pk=pid), me)
                for _, pid in first.resolved.new_accounts
            ]
            created = [
                groups.add_placeholder_member(group, name, me)
                for _, name in first.resolved.new_people
            ]
            real_people = dict(people)
            for (sw_user_id, _), member in zip(first.resolved.new_accounts, added, strict=True):
                real_people[sw_user_id] = member.pk
            for (sw_user_id, _), member in zip(first.resolved.new_people, created, strict=True):
                real_people[sw_user_id] = member.pk
            pre = evaluate(
                fetched,
                profile,
                Target(group, group.name, group.currency),
                me,
                real_people,
                accept_other_route=accept_other_route,
                me_sw_id=me_sw_id,
                manual_entries=manual_entries,
            )
            if target.is_new and pre.refusal_code is None and not pre.to_create:
                pre.refuse("nothing_to_import", "This Splitwise group has nothing to import.")
            if pre.refusal_code is not None:
                raise LedgerError(pre.refusal_code, pre.refusal or "", pre.refusal_data)
            result = pre.result
            assert result is not None
            rates_needed.store_typed(pre.manual)
            importer._write(result, group, profile)
            after = importer.balance_rows(
                group,
                fetched.sw_group,
                pre.currency_by_sw_id,
                pre.adjustments,
                pre.resolved.user_map,
            )
            bad = [b for b in after if b.status == "diff"]
            if bad:
                raise LedgerError(
                    "import_write_mismatch",
                    "; ".join(f"{b.name} {b.currency} {b.ours_cents}" for b in bad),
                )
            person_map.remember_members(
                profile,
                {person_map.id_key(sw): mid for sw, mid in pre.resolved.user_map.items()},
            )
    except IntegrityError as exc:
        raise LedgerError("import_conflict", "another import of this group is running") from exc
    except LedgerError as exc:
        if exc.code == "duplicate_external_id":
            raise LedgerError("import_conflict", "another import of this group is running") from exc
        raise
    batch = result.batch
    assert batch is not None
    return ImportOutcome(
        group=group,
        batch=batch,
        created_expenses=len(result.expenses),
        created_payments=len(result.settlements),
        skipped=sum(result.skipped.values()),
        adjusted=sum(1 for r in result.to_write if r.adjustments),
        members_created=created,
        accounts_added=added,
    )


def category_labels() -> dict[int, str]:
    return {
        c.id: f"{c.parent.name} › {c.name}" if c.parent_id else c.name
        for c in Category.objects.select_related("parent")
    }
