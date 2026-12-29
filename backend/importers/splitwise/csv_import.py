"""Splitwise CSV export -> one of our groups (plan 035 section 3). The only DB writer of the CSV
path; `preview` reads only.

The safety of the import is the balance check (step 6): the file's Total balance row is compared
with what the group will hold — its live `swcsv:<gc>:` rows plus the rows about to be created —
never with the file alone. Rows imported earlier that this file no longer contains (`only_ours`)
refuse the import; rows of this file deleted here (`deleted_here`) need an explicit accept.
`import_file` repeats every step under a lock on the group row and checks again after writing.
"""

import datetime
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from accounts.models import Profile
from accounts.services import limits
from accounts.services.access import require_confirmed
from ledger.errors import LedgerError
from ledger.models import (
    Category,
    Expense,
    ExpensePayer,
    ExpenseSplit,
    Group,
    ImportBatch,
    Member,
    Settlement,
    Source,
)
from ledger.services import groups, rates
from ledger.services.balances import net_balances
from ledger.services.groups import add_placeholder_member

from . import importer, person_map, rates_needed
from .csv import CsvFile, CsvRow, parse_csv
from .csv_mapper import (
    HOW_HAND,
    HOW_MARKER,
    ID_PREFIX,
    SKIP,
    CsvExpense,
    CsvMapped,
    CsvPayment,
    CsvSkipped,
    CsvUnassigned,
    Marker,
    PersonalChoice,
    assign_external_ids,
    is_zero_net,
    map_row,
    match_marker,
)
from .mapper import CategoryMap, format_cents

SOURCE = Source.SPLITWISE
MAX_BYTES = 2 * 1024 * 1024
NEW = "new"
IGNORE = "ignore"
NAME_MAX = 100
MARKER_MAX = 50
MARKER_POSITIONS = ("start", "end")

People = Mapping[str, Any]
Decision = PersonalChoice | str | None


@dataclass(frozen=True)
class PersonInfo:
    name: str
    has_amounts: bool
    suggested_member_id: int | None
    # 050: a remembered account not yet in the group, or a remembered placeholder name with no
    # member of that name. `remembered` says the suggestion came from an earlier import.
    suggested_profile_id: int | None = None
    suggested_new: bool = False
    remembered: bool = False


@dataclass(frozen=True)
class BalanceLine:
    """status: ok | ok_adjusted | deleted_here | diff | not_compared."""

    name: str
    member_id: int | None
    currency: str
    file_cents: int
    ours_cents: int
    deleted_cents: int
    whole_group_cents: int | None
    status: str


@dataclass(frozen=True)
class HeldRow:
    kind: str  # expense | payment
    date: datetime.date
    description: str
    amount_cents: int
    members: list[str]
    external_id: str


@dataclass(frozen=True)
class PersonalRow:
    """A zero-net row of this upload that is not already imported (045)."""

    line: int
    date: datetime.date
    description: str  # as in the file
    stored_description: str  # what an import stores (marker removed)
    amount_cents: int  # in the row's currency
    currency: str
    category: str
    assigned_to: str | None  # Splitwise name
    how: str | None  # marker | hand
    skipped: bool
    ambiguous: tuple[str, ...]


@dataclass
class Preview:
    file: CsvFile
    people: list[PersonInfo]
    mapped: bool = False
    rows: list[CsvMapped] = field(default_factory=list)
    errors: list[tuple[int, str, str]] = field(default_factory=list)
    balances: list[BalanceLine] = field(default_factory=list)
    only_ours: list[HeldRow] = field(default_factory=list)
    deleted_here: list[HeldRow] = field(default_factory=list)
    refusal_code: str | None = None
    refusal: str | None = None
    other_route_present: bool = False
    names: dict[int, str] = field(default_factory=dict)
    new_names: list[str] = field(default_factory=list)
    # 050: (Splitwise name, profile id) of accounts to add as members, in file order.
    new_accounts: list[tuple[str, int]] = field(default_factory=list)
    real_people: dict[str, int] = field(default_factory=dict)
    personal_rows: list[PersonalRow] = field(default_factory=list)
    refusal_data: dict[str, Any] | None = None
    # 049: see api_import.Preview.
    rates_missing: list[rates_needed.MissingRates] = field(default_factory=list)
    home_rates_missing: list[rates_needed.MissingRates] = field(default_factory=list)
    manual: dict = field(default_factory=dict)

    @property
    def to_create(self) -> list[CsvExpense | CsvPayment]:
        return [r for r in self.rows if isinstance(r, CsvExpense | CsvPayment)]

    @property
    def personal(self) -> dict[str, int]:
        """Zero-net rows of this upload not imported before: how each was decided."""
        out = {"total": 0, "by_marker": 0, "by_hand": 0, "skipped": 0, "unresolved": 0}
        for r in self.personal_rows:
            out["total"] += 1
            if r.skipped:
                out["skipped"] += 1
            elif r.how == HOW_MARKER:
                out["by_marker"] += 1
            elif r.how == HOW_HAND:
                out["by_hand"] += 1
            else:
                out["unresolved"] += 1
        return out

    @property
    def skipped(self) -> dict[str, int]:
        out = {"existing": 0, "zero_cost": 0, "no_effect": 0, "personal_skipped": 0}
        for r in self.rows:
            if isinstance(r, CsvSkipped):
                out[r.reason] += 1
        return out

    @property
    def can_import(self) -> bool:
        return self.mapped and self.refusal_code is None and bool(self.to_create)

    def refuse(self, code: str, message: str, data: dict[str, Any] | None = None) -> None:
        if self.refusal_code is None:
            self.refusal_code, self.refusal, self.refusal_data = code, message, data


@dataclass
class ImportOutcome:
    batch: ImportBatch
    created_expenses: int
    created_payments: int
    skipped: int
    adjusted: int
    members_created: list[Member]
    created_personal: int = 0
    accounts_added: list[Member] = field(default_factory=list)


def read_upload(upload: Any) -> tuple[bytes, str]:
    if upload.size > MAX_BYTES:
        raise LedgerError("file_too_large", f"{upload.size} bytes; the limit is {MAX_BYTES}")
    return upload.read(), str(getattr(upload, "name", "") or "")


def _signed(cents: int) -> str:
    return ("+" if cents > 0 else "") + format_cents(cents)


def api_import_present(group: Group) -> bool:
    """The group holds rows of a Splitwise import made with an API key (019/046)."""
    return any(
        model.all_objects.filter(group=group, source=SOURCE)
        .exclude(external_id__startswith=ID_PREFIX)
        .exists()
        for model in (Expense, Settlement)
    )


def _guard_group(group: Group, file: CsvFile) -> None:
    if group.currency not in file.currencies:
        raise LedgerError(
            "currency_mismatch",
            f"This file is in {', '.join(file.currencies)}; create a {file.currencies[0]} group "
            f"for it (this group is in {group.currency})",
        )


def _people_info(group: Group, file: CsvFile, owner: Profile | None) -> list[PersonInfo]:
    """A remembered match (050) wins over the exact-name match."""
    by_name = dict(Member.objects.filter(group=group).values_list("display_name", "id"))
    keys = {n: person_map.name_key(n) for n in file.people}
    memory = person_map.suggest(owner, group, keys.values()) if owner is not None else {}
    out = []
    for n in file.people:
        s = memory.get(keys[n])
        if s is None:
            out.append(PersonInfo(n, file.has_amounts(n), by_name.get(n)))
        else:
            out.append(
                PersonInfo(
                    n, file.has_amounts(n), s.member_id, s.profile_id, s.new, remembered=True
                )
            )
    return out


def _resolve_people(
    group: Group, file: CsvFile, people: People, preview: Preview, owner: Profile | None
) -> None:
    """Fills `names` and `real_people` (name -> member id, temporary ids for accounts to add
    and new people, in that order)."""
    rows = Member.objects.filter(group=group).values_list("id", "display_name", "profile_id")
    members = {mid: name for mid, name, _ in rows}
    by_profile = {pid: mid for mid, _, pid in rows if pid is not None}
    by_name = {name: mid for mid, name in members.items()}
    unknown = sorted(set(people) - set(file.people))
    if unknown:
        raise LedgerError("invalid_request", f"not a person in this file: {', '.join(unknown)}")
    accounts: dict[str, person_map.Account] = {}
    for name, choice in people.items():
        account = person_map.parse_account(choice, name)
        if account is None:
            continue
        if owner is None:
            raise LedgerError("profile_not_shared", groups.PROFILE_NOT_SHARED)
        person_map.check_account(owner, account)
        accounts[name] = account
    unmapped = [n for n in file.people if file.has_amounts(n) and people.get(n, IGNORE) == IGNORE]
    if unmapped:
        preview.refuse("unmapped_person", f"Match every person with amounts: {', '.join(unmapped)}")
        return
    next_id = max(members, default=0) + 1
    chosen: list[int] = []
    to_add: list[str] = []
    for name in file.people:
        if name in accounts:
            pid = accounts[name].profile_id
            if pid in by_profile:
                chosen.append(by_profile[pid])
                preview.real_people[name] = by_profile[pid]
                preview.names[by_profile[pid]] = members[by_profile[pid]]
            else:
                to_add.append(name)
    added: set[int] = set()
    display = dict(
        Profile.objects.filter(pk__in=[accounts[n].profile_id for n in to_add]).values_list(
            "pk", "display_name"
        )
    )
    for name in to_add:
        pid = accounts[name].profile_id
        if pid in added:
            preview.refuse("map_not_one_to_one", "two Splitwise people are matched to one member")
            return
        clean = display[pid].strip()
        if clean.casefold() in {n.casefold() for n in by_name}:
            preview.refuse(
                "name_taken",
                f"{clean} is already a member of this group: match {name} to that member instead",
            )
            return
        added.add(pid)
        by_name[clean] = next_id
        preview.real_people[name] = next_id
        preview.names[next_id] = clean
        preview.new_accounts.append((name, pid))
        next_id += 1
    for name in file.people:
        choice = people.get(name, IGNORE)
        if choice == IGNORE or name in accounts:
            continue
        if choice == NEW:
            clean = name.strip()
            if not 1 <= len(clean) <= NAME_MAX:
                preview.refuse("invalid_display_name", f"{name!r}: a name has 1 to 100 characters")
                return
            if clean in by_name:
                preview.refuse(
                    "name_taken",
                    f"{clean} is already a member of this group: match {clean} to the existing "
                    "member instead of adding a new person",
                )
                return
            preview.real_people[name] = next_id
            preview.names[next_id] = clean
            preview.new_names.append(name)
            next_id += 1
            continue
        if isinstance(choice, bool) or not isinstance(choice, int):
            raise LedgerError(
                "invalid_request",
                f"{name}: expected a member id, {{\"profile\": <id>}}, 'new' or 'ignore'",
            )
        if choice not in members:
            preview.refuse("member_not_in_group", f"member {choice} is not in this group")
            return
        chosen.append(choice)
        preview.real_people[name] = choice
        preview.names[choice] = members[choice]
    if len(set(chosen)) != len(chosen):
        preview.refuse("map_not_one_to_one", "two Splitwise people are matched to one member")


def _decisions(
    file: CsvFile,
    preview: Preview,
    personal: Mapping[str, Any] | None,
    markers: Mapping[str, Any] | None,
) -> tuple[dict[int, Decision], dict[int, tuple[str | None, tuple[str, ...]]]]:
    """line -> decision for every zero-net row, and line -> (chosen Splitwise name, people
    whose markers matched when ambiguous). An explicit choice wins over a marker; nothing is
    decided otherwise (045: never guess)."""
    zero = {r.line: r for r in file.rows if is_zero_net(r)}
    choosable = set(preview.real_people)
    if personal is not None and not isinstance(personal, Mapping):
        raise LedgerError("invalid_request", "personal must be a JSON object")
    if markers is not None and not isinstance(markers, Mapping):
        raise LedgerError("invalid_request", "markers must be a JSON object")
    chosen: dict[int, str] = {}
    for key, value in (personal or {}).items():
        line = int(key) if isinstance(key, str) and key.isascii() and key.isdigit() else None
        if line not in zero:
            raise LedgerError(
                "invalid_request", f"personal: line {key} is not a row someone paid for themselves"
            )
        if value != SKIP and (not isinstance(value, str) or value not in choosable):
            raise LedgerError(
                "invalid_request", f"personal: line {key}: expected a matched person or 'skip'"
            )
        chosen[line] = value
    parsed: dict[str, Marker] = {}
    for name, raw in (markers or {}).items():
        if name not in choosable:
            raise LedgerError("invalid_request", f"markers: {name!r} is not a matched person")
        if not isinstance(raw, Mapping):
            raise LedgerError("invalid_request", f"markers: {name}: expected {{text, at}}")
        text, at = raw.get("text", ""), raw.get("at")
        if not isinstance(text, str) or len(text) > MARKER_MAX:
            raise LedgerError("invalid_request", f"markers: {name}: text of 0 to 50 characters")
        if at not in MARKER_POSITIONS:
            raise LedgerError("invalid_request", f"markers: {name}: at is 'start' or 'end'")
        parsed[name] = Marker(text, at)

    out: dict[int, Decision] = {}
    info: dict[int, tuple[str | None, tuple[str, ...]]] = {}
    for line, row in zero.items():
        if line in chosen:
            value = chosen[line]
            if value == SKIP:
                out[line] = SKIP
                info[line] = (None, ())
            else:
                member = preview.real_people[value]
                out[line] = PersonalChoice(member, row.description, HOW_HAND)
                info[line] = (value, ())
            continue
        match = match_marker(row.description, parsed)
        if match.name is not None:
            member = preview.real_people[match.name]
            out[line] = PersonalChoice(member, match.description, HOW_MARKER)
            info[line] = (match.name, ())
        else:
            out[line] = None
            info[line] = (None, match.ambiguous)
    return out, info


def _personal_rows(
    file: CsvFile,
    rows: Iterable[CsvMapped],
    info: Mapping[int, tuple[str | None, tuple[str, ...]]],
) -> list[PersonalRow]:
    by_line: dict[int, CsvRow] = {r.line: r for r in file.rows}
    out: list[PersonalRow] = []
    for r in rows:
        if isinstance(r, CsvExpense) and r.personal_how:
            stored, skipped, how = r.description, False, r.personal_how
        elif isinstance(r, CsvSkipped) and r.reason == "personal_skipped":
            stored, skipped, how = r.description, True, None
        elif isinstance(r, CsvUnassigned):
            stored, skipped, how = r.description, False, None
        else:
            continue
        src = by_line[r.line]
        name, ambiguous = info.get(r.line, (None, ()))
        out.append(
            PersonalRow(
                line=r.line,
                date=src.date,
                description=src.description,
                stored_description=stored,
                amount_cents=src.cost_cents,
                currency=src.currency,
                category=src.category,
                assigned_to=name,
                how=how,
                skipped=skipped,
                ambiguous=ambiguous,
            )
        )
    return out


def _held(group: Group, ids: Iterable[str] | None = None, *, live: bool) -> dict[str, Any]:
    """external id -> Expense | Settlement, this group's CSV-imported rows."""
    out: dict[str, Any] = {}
    for model in (Expense, Settlement):
        manager = model.objects if live else model.all_objects
        rows = manager.filter(group=group, source=SOURCE, external_id__startswith=ID_PREFIX)
        if ids is not None:
            rows = rows.filter(external_id__in=list(ids))
        out.update({r.external_id: r for r in rows})
    return out


def _held_row(row: Any, names: Mapping[int, str]) -> HeldRow:
    if isinstance(row, Settlement):
        ids = [row.from_member_id, row.to_member_id]
        kind, description = "payment", row.notes
    else:
        ids = sorted(
            {p.member_id for p in row.payers.all()} | {s.member_id for s in row.splits.all()}
        )
        kind, description = "expense", row.description
    return HeldRow(
        kind=kind,
        date=row.date,
        description=description,
        amount_cents=row.amount_cents,
        members=[names.get(i, f"#{i}") for i in ids],
        external_id=row.external_id,
    )


def db_nets(group: Group, prefix: str) -> dict[int, int]:
    """Per member net over this group's live rows whose external id starts with `prefix`."""
    nets: dict[int, int] = {}

    def add(rows, key: str, field_name: str, sign: int) -> None:
        for r in rows.values(key).annotate(total=Sum(field_name)):
            nets[r[key]] = nets.get(r[key], 0) + sign * r["total"]

    live = {
        "expense__group": group,
        "expense__source": SOURCE,
        "expense__external_id__startswith": prefix,
        "expense__deleted_at__isnull": True,
    }
    add(ExpensePayer.objects.filter(**live), "member_id", "paid_cents", 1)
    add(ExpenseSplit.objects.filter(**live), "member_id", "owed_cents", -1)
    settlements = Settlement.objects.filter(
        group=group, source=SOURCE, external_id__startswith=prefix
    )
    add(settlements, "from_member_id", "amount_cents", 1)
    add(settlements, "to_member_id", "amount_cents", -1)
    return nets


def _add(into: dict[int, int], nets: Mapping[int, int]) -> None:
    for member, cents in nets.items():
        into[member] = into.get(member, 0) + cents


def _map_rows(
    group: Group, file: CsvFile, preview: Preview, decisions: Mapping[int, Decision]
) -> None:
    # Defaults only (058): a household's "Groceries" must never catch an import by name.
    categories = CategoryMap.by_name(
        Category.objects.filter(is_default=True).values_list("id", "parent__name", "name")
    )

    def rate_for(day: datetime.date, currency: str):
        return rates.rate(day, currency, group.currency, preview.manual)

    rows: list[CsvMapped] = []
    for row in file.rows:
        try:
            rows.append(
                map_row(
                    row,
                    member_for=preview.real_people,
                    categories=categories,
                    group_id=group.pk,
                    group_currency=group.currency,
                    rate_for=rate_for,
                    personal=decisions.get(row.line),
                )
            )
        except LedgerError as exc:
            preview.errors.append((row.line, exc.code, exc.message))
    # Zero-net rows (decided or not) take part, so no decision ever moves an id; their keys
    # have an empty people part and never collide with 035's rows (ADR 006 addendum 045).
    assign_external_ids(r for r in rows if not isinstance(r, CsvSkipped) or r.key)
    held_any = _held(group, [r.external_id for r in rows if r.external_id], live=False)

    def existing(r: CsvMapped) -> CsvSkipped:
        amount = r.amount_cents if isinstance(r, CsvExpense | CsvPayment) else r.cost_cents
        return CsvSkipped(
            r.line,
            r.date,
            r.description,
            r.currency,
            amount,
            "existing",
            r.external_id,
            None if isinstance(r, CsvSkipped) else r,
        )

    preview.rows = [existing(r) if r.external_id and r.external_id in held_any else r for r in rows]
    deleted = {i for i, h in held_any.items() if h.deleted_at is not None}
    file_ids = {r.external_id for r in rows if r.external_id}
    held_live = _held(group, live=True)
    member_names = dict(Member.objects.filter(group=group).values_list("id", "display_name"))
    preview.only_ours = sorted(
        (_held_row(h, member_names) for i, h in held_live.items() if i not in file_ids),
        key=lambda h: (h.date, h.description),
    )
    preview.deleted_here = sorted(
        (_held_row(held_any[i], member_names) for i in deleted),
        key=lambda h: (h.date, h.description),
    )


def _mapped_of(r: CsvMapped) -> CsvExpense | CsvPayment | CsvUnassigned | None:
    if isinstance(r, CsvSkipped):
        return r.row
    return r


def _balances(group: Group, file: CsvFile, preview: Preview) -> None:
    gc = group.currency
    people = preview.real_people
    file_total: dict[str, dict[int, int]] = {}
    for currency, cells in file.totals.items():
        for name, cents in cells.items():
            if name in people:
                per = file_total.setdefault(currency, {})
                per[people[name]] = per.get(people[name], 0) + cents

    # The file must add up to its own Total row (an edited or cut file does not).
    if gc in file.totals:
        sums = dict.fromkeys(file.people, 0)
        for row in file.rows:
            if row.currency == gc:
                for name, cents in row.nets.items():
                    sums[name] += cents
        off = [n for n in file.people if sums[n] != file.totals[gc].get(n, 0)]
        if off:
            preview.refuse(
                "file_total_mismatch",
                "The file does not add up to its own Total balance row for "
                + ", ".join(
                    f"{n} (rows {_signed(sums[n])}, total {_signed(file.totals[gc].get(n, 0))})"
                    for n in off
                ),
            )

    deleted_ids = {h.external_id for h in preview.deleted_here}
    ours: dict[str, dict[int, int]] = {}
    adjust: dict[int, int] = {}
    deleted: dict[int, int] = {}
    new_any: dict[int, int] = {}
    currencies = sorted(set(file.currencies) | {gc})
    for currency in currencies:
        ours[currency] = db_nets(group, f"{ID_PREFIX}{currency}:")
    for r in preview.rows:
        mapped = _mapped_of(r)
        if mapped is None:
            continue
        if not isinstance(r, CsvSkipped):
            _add(ours[mapped.currency], mapped.nets())
            _add(new_any, mapped.nets())
        if mapped.currency == gc:
            for adj in mapped.adjustments:
                adjust[adj.member_id] = adjust.get(adj.member_id, 0) + adj.delta
            if mapped.external_id in deleted_ids:
                _add(deleted, mapped.nets())

    whole: dict[int, int] | None = None
    others = (
        Expense.objects.filter(group=group)
        .exclude(source=SOURCE, external_id__startswith=ID_PREFIX)
        .exists()
        or Settlement.objects.filter(group=group)
        .exclude(source=SOURCE, external_id__startswith=ID_PREFIX)
        .exists()
    )
    if others:
        whole = dict(net_balances(group))
        _add(whole, new_any)

    member_ids = sorted(set(people.values()))
    lines: list[BalanceLine] = []
    diffs: list[str] = []
    for member in member_ids:
        name = preview.names[member]
        f = file_total.get(gc, {}).get(member, 0)
        o = ours[gc].get(member, 0)
        a = adjust.get(member, 0)
        d = deleted.get(member, 0)
        if o == f:
            status = "ok"
        elif o == f + a:
            status = "ok_adjusted"
        elif d != 0 and o + d in (f, f + a):
            status = "deleted_here"
        else:
            status = "diff"
            diffs.append(f"{name}: Splitwise {_signed(f)}, after import {_signed(o)}")
        lines.append(
            BalanceLine(
                name, member, gc, f, o, d, None if whole is None else whole.get(member, 0), status
            )
        )
    for currency in currencies:
        if currency == gc:
            continue
        for member in member_ids:
            lines.append(
                BalanceLine(
                    preview.names[member],
                    member,
                    currency,
                    file_total.get(currency, {}).get(member, 0),
                    ours[currency].get(member, 0),
                    0,
                    None,
                    "not_compared",
                )
            )
    preview.balances = lines
    if preview.only_ours:
        preview.refuse(
            "rows_not_in_file",
            f"{len(preview.only_ours)} row(s) imported earlier are not in this file. If you "
            "edited or deleted them in Splitwise, delete them here and upload again; if you "
            "matched a person differently from the last import, match them as before; if this "
            "is an older export, upload the newest one.",
        )
    if diffs:
        preview.refuse("balance_mismatch", "Balances differ for " + "; ".join(diffs))


def _needed(group: Group, file: CsvFile) -> rates_needed.Needed:
    return rates_needed.needed_days(((r.currency, r.date) for r in file.rows), group.currency)


def fill_rates(group: Group, data: bytes, date_order: str | None) -> None:
    """049: network, before any transaction, under the request's rate budget. A file that does
    not parse fetches nothing; `prepare` then reports why."""
    try:
        file = parse_csv(data, date_order)
    except LedgerError:
        return
    rates_needed.ensure_all(_needed(group, file), rates_needed.request_deadline())


def prepare(
    group: Group,
    data: bytes,
    *,
    people: People | None,
    date_order: str | None = None,
    accept_deleted: bool = False,
    personal: Mapping[str, Any] | None = None,
    markers: Mapping[str, Any] | None = None,
    accept_other_route: bool = False,
    manual: list[rates_needed.ManualEntry] | None = None,
    owner: Profile | None = None,
) -> Preview:
    """Steps 1–6 of plan 035 section 3. Raises LedgerError only for a file it cannot use at
    all, a malformed choice, or an account `owner` may not choose (050, `profile_not_shared`);
    every other problem is a refusal on the returned preview. `owner` = the importing profile:
    remembered matches, and the only one who may choose accounts."""
    file = parse_csv(data, date_order)
    _guard_group(group, file)
    preview = Preview(file=file, people=_people_info(group, file, owner), errors=list(file.errors))
    preview.other_route_present = api_import_present(group)
    if people is None:
        return preview
    if preview.other_route_present and not accept_other_route:
        # 046: a warning the user confirms, no longer a hard stop. Ids of the two routes differ,
        # so nothing else would stop the same history being counted twice.
        preview.refuse(
            "splitwise_api_import_present",
            "This group already holds this Splitwise history imported with an API key. "
            "Importing the CSV too counts every expense twice.",
        )
    _resolve_people(group, file, people, preview, owner)
    if preview.refusal_code is not None:
        return preview
    needed = _needed(group, file)
    preview.manual = rates_needed.overlay(needed, manual or [])
    preview.home_rates_missing = rates_needed.missing(needed.for_home, preview.manual)
    preview.rates_missing = rates_needed.missing(needed.for_import, preview.manual)
    if preview.rates_missing:
        preview.refuse(
            "rates_missing",
            rates_needed.message(preview.rates_missing),
            {"missing": [m.data() for m in preview.rates_missing]},
        )
        return preview
    decisions, info = _decisions(file, preview, personal, markers)
    preview.mapped = True
    _map_rows(group, file, preview, decisions)
    preview.personal_rows = _personal_rows(file, preview.rows, info)
    if preview.errors:
        preview.refuse(
            "bad_splitwise_rows",
            f"{len(preview.errors)} row(s) cannot be read: "
            + "; ".join(
                f"line {line}: {detail or code}" for line, code, detail in preview.errors[:5]
            ),
        )
    _balances(group, file, preview)
    if preview.deleted_here and not accept_deleted and preview.refusal_code is None:
        if any(b.status == "deleted_here" for b in preview.balances):
            preview.refuse(
                "deleted_rows_not_accepted",
                f"{len(preview.deleted_here)} row(s) of this file were deleted here after an "
                "earlier import; confirm that you deleted them on purpose",
            )
    unresolved = preview.personal["unresolved"]
    if unresolved:
        preview.refuse(
            "personal_rows_unresolved",
            f"{unresolved} expense(s) someone paid for themselves need a person or Skip: "
            "Splitwise's export does not say who paid them",
        )
    if owner is not None:
        try:
            if preview.new_accounts:
                require_confirmed(owner)
            new_people = [*preview.new_accounts, *preview.new_names]
            limits.check_import(group, owner, len(preview.to_create), new_people)
        except LedgerError as exc:
            preview.refuse(exc.code, exc.message, exc.data)
    return preview


def import_file(
    group: Group,
    me: Member,
    data: bytes,
    file_name: str,
    *,
    people: People,
    date_order: str | None = None,
    accept_deleted: bool = False,
    personal: Mapping[str, Any] | None = None,
    markers: Mapping[str, Any] | None = None,
    accept_other_route: bool = False,
    manual: list[rates_needed.ManualEntry] | None = None,
) -> ImportOutcome:
    owner = me.profile
    choices = {
        "personal": personal,
        "markers": markers,
        "accept_other_route": accept_other_route,
        "manual": manual,
        "owner": owner,
    }
    try:
        with transaction.atomic():
            # Serialises two imports into one group (two tabs, a double tap): the second waits
            # here, then sees the first one's rows as `existing`.
            group = Group.objects.select_for_update().get(pk=group.pk)
            pre = prepare(
                group,
                data,
                people=people,
                date_order=date_order,
                accept_deleted=accept_deleted,
                **choices,
            )
            if pre.refusal_code is not None:
                raise LedgerError(pre.refusal_code, pre.refusal or "", pre.refusal_data)
            # Accounts first, then placeholders: the order of the preview's temporary ids.
            added = [
                groups.add_profile_member(group, Profile.objects.get(pk=pid), me)
                for _, pid in pre.new_accounts
            ]
            created = [add_placeholder_member(group, name, me) for name in pre.new_names]
            if created or added:
                real = {k: v for k, v in people.items()}
                for (name, _), member in zip(pre.new_accounts, added, strict=True):
                    real[name] = member.pk
                for name, member in zip(pre.new_names, created, strict=True):
                    real[name] = member.pk
                pre = prepare(
                    group,
                    data,
                    people=real,
                    date_order=date_order,
                    accept_deleted=accept_deleted,
                    **choices,
                )
                if pre.refusal_code is not None:
                    raise LedgerError(pre.refusal_code, pre.refusal or "", pre.refusal_data)
            rates_needed.store_typed(pre.manual)
            batch = ImportBatch.objects.create(
                group=group,
                source=SOURCE,
                label=f"splitwise csv {file_name}"[:200],
                counts_for=owner,
            )
            to_create = pre.to_create
            importer._write_rows(group, to_create, batch)
            skipped = sum(pre.skipped.values())
            batch.rows_seen = len(pre.rows)
            batch.rows_created = len(to_create)
            batch.rows_skipped = skipped
            if batch.rows_seen != batch.rows_created + batch.rows_skipped:
                raise LedgerError("import_count_mismatch", f"{batch.rows_seen} seen")
            batch.finished_at = timezone.now()
            batch.save()

            # Step 6 again, the database now the only source: everything is held, nothing to
            # create, so `ours` is exactly what the group holds.
            after = prepare(
                group,
                data,
                people={**people, **pre.real_people},
                date_order=date_order,
                accept_deleted=accept_deleted,
                **choices,
            )
            bad = [b for b in after.balances if b.status == "diff"]
            if bad or after.only_ours or after.to_create or after.refusal_code is not None:
                raise LedgerError(
                    "import_write_mismatch",
                    after.refusal
                    or "; ".join(f"{b.name} {b.status}" for b in bad)
                    or f"{len(after.to_create)} row(s) were not written",
                )
            if owner is not None:
                person_map.remember_members(
                    owner, {person_map.name_key(n): mid for n, mid in after.real_people.items()}
                )
    except IntegrityError as exc:
        raise LedgerError("import_conflict", "another import of this file is running") from exc
    except LedgerError as exc:
        if exc.code == "duplicate_external_id":
            raise LedgerError("import_conflict", "another import of this file is running") from exc
        raise
    return ImportOutcome(
        batch=batch,
        created_expenses=sum(isinstance(r, CsvExpense) and not r.personal_how for r in to_create),
        created_payments=sum(isinstance(r, CsvPayment) for r in to_create),
        skipped=skipped,
        adjusted=sum(bool(r.adjustments) for r in to_create),
        members_created=created,
        accounts_added=added,
        created_personal=sum(isinstance(r, CsvExpense) and bool(r.personal_how) for r in to_create),
    )
