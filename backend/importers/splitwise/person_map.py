"""Matching Splitwise people to Sharelo accounts, and remembering matches (050, ADR 015).

Both import routes (046 API, 035 CSV) share three things from here:

- the choice value `{"profile": <id>}`, parsed by `parse_account`;
- `check_account`, the one privacy rule: only a profile the importer already shares a group
  with may be chosen. A stranger's id and an id nobody has get the same raised error, so the
  answer never says whether a profile exists, and the import writes nothing;
- the memory: `remember_members` after a successful import, `suggest` when the next import's
  "Match people" opens. Keys are `id:<splitwise user id>` (API) or `name:<folded name>` (CSV).
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from django.utils import timezone

from accounts.models import Profile
from importers.models import SplitwisePersonMap
from ledger.errors import LedgerError
from ledger.models import Group, Member
from ledger.services import groups

ACCOUNT_KEY = "profile"
KEY_MAX = 200


@dataclass(frozen=True)
class Account:
    """The choice "this Splitwise person is that Sharelo account"."""

    profile_id: int


def parse_account(value: Any, where: str) -> Account | None:
    """`{"profile": <int>}` → Account; any other object → invalid_request; not an object → None
    (the caller checks its own values)."""
    if not isinstance(value, Mapping):
        return None
    pid = value.get(ACCOUNT_KEY)
    if set(value) != {ACCOUNT_KEY} or isinstance(pid, bool) or not isinstance(pid, int):
        raise LedgerError("invalid_request", f'{where}: an account is {{"profile": <id>}}')
    return Account(pid)


def check_account(owner: Profile, choice: Account) -> None:
    if not groups.is_shareable(owner, choice.profile_id):
        raise LedgerError("profile_not_shared", groups.PROFILE_NOT_SHARED)


def id_key(sw_user_id: int) -> str:
    return f"id:{sw_user_id}"


def fold(name: str) -> str:
    return " ".join(name.split()).casefold()


def name_key(name: str) -> str:
    return ("name:" + fold(name))[:KEY_MAX]


def id_keys_of(owner: Profile) -> list[str]:
    """Every API-route key the owner remembers."""
    return list(
        SplitwisePersonMap.objects.filter(owner=owner, sw_key__startswith="id:").values_list(
            "sw_key", flat=True
        )
    )


def accounts(owner: Profile) -> list[dict[str, Any]]:
    """The accounts the import pages offer: display name and one group we share, never an
    email. `via_group` is the lowest-id shared group, so two people of one name differ."""
    mine = set(Member.objects.filter(profile=owner).values_list("group_id", flat=True))
    shared = (
        Member.objects.filter(group_id__in=mine, profile__isnull=False)
        .exclude(profile=owner)
        .order_by("group_id")
        .values_list("profile_id", "profile__display_name", "group__name")
    )
    out: dict[int, dict[str, Any]] = {}
    for pid, name, group_name in shared:
        out.setdefault(pid, {"profile_id": pid, "display_name": name, "via_group": group_name})
    return sorted(out.values(), key=lambda a: (a["display_name"].casefold(), a["profile_id"]))


@dataclass(frozen=True)
class Suggestion:
    """Exactly one of: a member of the target, an account to add, a new person."""

    member_id: int | None = None
    profile_id: int | None = None
    new: bool = False


def suggest(owner: Profile, group: Group | None, keys: Iterable[str]) -> dict[str, Suggestion]:
    """The remembered matches for `keys`, resolved against the target `group` (None = a new
    group). A profile no longer shared, or the owner's own profile outside a group, suggests
    nothing; a placeholder name with no member of that name suggests a new person."""
    rows = list(SplitwisePersonMap.objects.filter(owner=owner, sw_key__in=list(keys)))
    if not rows:
        return {}
    by_profile: dict[int, int] = {}
    by_name: dict[str, int] = {}
    if group is not None:
        for mid, pid, name in Member.objects.filter(group=group).values_list(
            "id", "profile_id", "display_name"
        ):
            if pid is not None:
                by_profile[pid] = mid
            by_name.setdefault(fold(name), mid)
    wanted = {r.profile_id for r in rows if r.profile_id is not None}
    shareable = set(
        groups.shareable_profiles(owner).filter(pk__in=wanted).values_list("pk", flat=True)
    )
    out: dict[str, Suggestion] = {}
    for r in rows:
        if r.profile_id is not None:
            if r.profile_id in by_profile:
                out[r.sw_key] = Suggestion(member_id=by_profile[r.profile_id])
            elif r.profile_id in shareable:
                out[r.sw_key] = Suggestion(profile_id=r.profile_id)
        elif fold(r.placeholder_name) in by_name:
            out[r.sw_key] = Suggestion(member_id=by_name[fold(r.placeholder_name)])
        else:
            out[r.sw_key] = Suggestion(new=True)
    return out


def remember_members(owner: Profile, matched: Mapping[str, int]) -> None:
    """`matched` = key → the real member id it was imported as. A member with a profile is
    remembered as that profile (the owner's own member too), any other as its name. One
    `INSERT … ON CONFLICT DO UPDATE`, so two imports writing the same key never fail."""
    if not matched:
        return
    members = {
        m.pk: m
        for m in Member.objects.filter(pk__in=set(matched.values())).only("profile", "display_name")
    }
    now = timezone.now()
    rows = [
        SplitwisePersonMap(
            owner=owner,
            sw_key=key,
            profile_id=members[mid].profile_id,
            placeholder_name=""
            if members[mid].profile_id is not None
            else members[mid].display_name,
            updated_at=now,
        )
        for key, mid in sorted(matched.items())
    ]
    SplitwisePersonMap.objects.bulk_create(
        rows,
        update_conflicts=True,
        unique_fields=["owner", "sw_key"],
        update_fields=["profile", "placeholder_name", "updated_at"],
    )
