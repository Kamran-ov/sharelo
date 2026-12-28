"""Shop rules: merchant text → category and split, for the bank review list (021), or → always
skip (064, ADR 022)."""

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models.functions import Lower
from django.utils import timezone

from importers.banks.common import collapse_spaces
from importers.models import BankDirection, PendingBankRow, RuleAction, ShopRule
from ledger.errors import LedgerError
from ledger.models import Category, Group, Member, MerchantMemory, SplitType
from ledger.services.merchants import merchant_key
from ledger.services.sharing import ended_members, sharing_ids
from ledger.services.splits import split_for_preset


def match_key(text: str) -> str:
    return collapse_spaces(text).casefold()


def row_text(row: PendingBankRow) -> str:
    """The shop name of a row: what "remember" stores and what history compares."""
    return collapse_spaces(row.merchant) or collapse_spaces(row.description)


def shop_key(row: PendingBankRow) -> str:
    """The shop's identity: "" only for a row without any text, which no rule may match."""
    return merchant_key(row_text(row))


def is_exact(rule: ShopRule, row: PendingBankRow) -> bool:
    """The rule was written for exactly this shop text."""
    text = match_key(row_text(row))
    return bool(text) and match_key(rule.match_text) == text


def has_exact(rules: Iterable[ShopRule], row: PendingBankRow) -> bool:
    """An add rule for exactly this shop text: it beats an always-skip rule and an own name."""
    return any(r.action == RuleAction.ADD and is_exact(r, row) for r in rules)


def applicable_rule(rules: Iterable[ShopRule], row: PendingBankRow) -> ShopRule | None:
    """THE rule for a row; staging and the suggestions both ask here, so they cannot disagree.

    1. when an add rule has exactly the row's text, the add rules decide (longest text, 021);
    2. a skip rule with the row's merchant key (the whole shop, never a part: it acts without a
    look; money out only, so a refund is always seen); 3. an add rule contained in the text.
    """
    rules = list(rules)
    if has_exact(rules, row):
        return find_rule(rules, row)
    key = shop_key(row)
    if key and row.direction == BankDirection.OUT:
        skips = [
            r for r in rules if r.action == RuleAction.SKIP and merchant_key(r.match_text) == key
        ]
        if skips:
            return min(skips, key=lambda r: r.pk)
    return find_rule(rules, row)


def saved_rule(rules: Iterable[ShopRule], row: PendingBankRow) -> ShopRule | None:
    """What is saved for the row's shop now: the rule that applies, else one with the same key
    (Remember with the other action would end it, so the page must be able to say so)."""
    rules = list(rules)
    found = applicable_rule(rules, row)
    key = shop_key(row)
    if found is None and key and row.direction == BankDirection.OUT:
        found = min(
            (r for r in rules if merchant_key(r.match_text) == key),
            key=lambda r: r.pk,
            default=None,
        )
    return found


def outranks_remember(rule: ShopRule, row: PendingBankRow) -> bool:
    """An add rule on the description longer than the shop text keeps deciding this shop even
    after Remember saves one (021: the longest text wins)."""
    return rule.action == RuleAction.ADD and len(match_key(rule.match_text)) > len(
        match_key(row_text(row))
    )


def find_rule(rules: Iterable[ShopRule], row: PendingBankRow) -> ShopRule | None:
    """The add rule contained in the row's text. Longest matching text wins; ties go to the
    lowest id, so order never matters."""
    # The third haystack lets a rule made from a learned shop (its text is a merchant_key, 030)
    # match the raw bank text it was learned from.
    haystacks = (
        match_key(row.merchant),
        match_key(row.description),
        merchant_key(row_text(row)),
    )
    best: ShopRule | None = None
    for rule in rules:
        if rule.action != RuleAction.ADD:
            continue
        needle = match_key(rule.match_text)
        if not needle or not any(needle in h for h in haystacks):
            continue
        if (
            best is None
            or len(needle) > len(match_key(best.match_text))
            or (len(needle) == len(match_key(best.match_text)) and rule.pk < best.pk)
        ):
            best = rule
    return best


def check_split(
    group: Group, payer_id: int, preset: str, params: Mapping[str, Any]
) -> dict[str, Any]:
    """Dry run: a bad split fails when it is saved, not on the next bank row. Returns the params to
    store: once somebody left, "all for the other" is saved by name (076, `Shared.usable`)."""
    member_ids = sharing_ids(group)
    shares = split_for_preset(preset, 100, member_ids, payer_id, params)
    if preset == SplitType.FULL_FOR_OTHER and "other_id" not in params and ended_members(group):
        [other] = shares
        return {"other_id": other}
    return dict(params)


def check_category(category: Category) -> None:
    if category.children.exists():
        raise LedgerError("invalid_category", "pick a sub-category, not a main type")


def save_rule(
    group: Group,
    member: Member,
    *,
    match_text: str,
    category: Category,
    preset: str,
    params: Mapping[str, Any] | None = None,
    rule: ShopRule | None = None,
    upsert: bool = False,
) -> ShopRule:
    """Create, or update `rule`. With `upsert` ("remember"), a live rule with the same text is
    updated instead of refused as `duplicate_rule`. Always-skip rules of the same shop end (064):
    a shop has one saved answer."""
    if member.group_id != group.id:
        raise LedgerError("member_not_in_group", "the member must belong to the group")
    text = collapse_spaces(match_text)
    if not text:
        raise LedgerError("invalid_request", "the shop text is empty")
    params = dict(params or {})
    check_category(category)
    # A stored split that rests (076: it names somebody without access) does not stop a new text
    # or category; it stays unused all the same.
    if rule is None or (preset, params) != (rule.preset, rule.params):
        params = check_split(group, member.id, preset, params)
    if rule is not None and rule.action != RuleAction.ADD:
        raise LedgerError("skip_rule_not_editable", "stop skipping the shop, then add a rule")
    with transaction.atomic():
        _end_same_shop(group, text, RuleAction.SKIP)
        return _save_add(group, member, text, category, preset, params, rule, upsert)


def _end_same_shop(group: Group, text: str, action: str) -> None:
    key = merchant_key(text)
    for other in ShopRule.objects.select_for_update().filter(group=group, action=action):
        if merchant_key(other.match_text) == key:
            delete_rule(other)


def save_skip_rule(group: Group, member: Member, text: str) -> ShopRule:
    """Always skip this shop (064). Add rules of the same shop end; saving it twice is one rule."""
    if member.group_id != group.id:
        raise LedgerError("member_not_in_group", "the member must belong to the group")
    text = collapse_spaces(text)[:200].rstrip()
    key = merchant_key(text)
    if not key:
        # An empty key would mean "every row without a text".
        raise LedgerError("no_shop_text", "this row has no shop name to remember")
    with transaction.atomic():
        _end_same_shop(group, text, RuleAction.ADD)
        for rule in ShopRule.objects.filter(group=group, action=RuleAction.SKIP).order_by("id"):
            if merchant_key(rule.match_text) == key:
                return rule
        try:
            with transaction.atomic():
                return ShopRule.objects.create(
                    group=group,
                    created_by=member,
                    match_text=text,
                    action=RuleAction.SKIP,
                    category=None,
                    preset="",
                )
        except IntegrityError:
            # Someone saved the same text at the same moment: a skip is ours too, anything else
            # is a race the caller may repeat.
            winner = _live_rule(group, text)
            if winner is not None and winner.action == RuleAction.SKIP:
                return winner
            raise


def _save_add(
    group: Group,
    member: Member,
    text: str,
    category: Category,
    preset: str,
    params: dict[str, Any],
    rule: ShopRule | None,
    upsert: bool,
) -> ShopRule:
    if rule is None and upsert:
        rule = _live_rule(group, text)
    if rule is None:
        rule = ShopRule(group=group, created_by=member)
    try:
        return _write(rule, text, category, preset, params)
    except IntegrityError as exc:
        # A concurrent first "remember" for the same shop won the one-live-rule constraint
        # (038): an upsert applies itself to the winner's rule, once; anything else is refused.
        winner = _live_rule(group, text) if upsert and rule.pk is None else None
        if winner is None:
            raise LedgerError("duplicate_rule", f"a rule for {text!r} already exists") from exc
    try:
        return _write(winner, text, category, preset, params)
    except IntegrityError as exc:
        raise LedgerError("duplicate_rule", f"a rule for {text!r} already exists") from exc


def patch_rule(
    rule: ShopRule,
    member: Member,
    changes: Mapping[str, Any],
    to_service: Callable[[str, Mapping[str, Any] | None], tuple[str, dict[str, Any]]] | None = None,
) -> ShopRule:
    """A partial edit: every key absent from `changes` keeps the stored value (039).

    `params` without `preset` applies to the stored preset; `preset` without `params` keeps the
    stored params. `to_service` translates the merged (preset, params) from API vocabulary when
    either was given (the API passes `to_service_preset`); the stored pair is already in service
    vocabulary.
    """
    if rule.action != RuleAction.ADD:
        raise LedgerError("skip_rule_not_editable", "stop skipping the shop, then add a rule")
    merged: dict[str, Any] = {
        "match_text": rule.match_text,
        "category": rule.category,
        "preset": rule.preset,
        "params": rule.params,
        **changes,
    }
    if to_service is not None and ("preset" in changes or "params" in changes):
        merged["preset"], merged["params"] = to_service(merged["preset"], merged["params"])
    return save_rule(rule.group, member, rule=rule, **merged)


def _live_rule(group: Group, text: str) -> ShopRule | None:
    return (
        ShopRule.objects.filter(group=group)
        .annotate(key=Lower("match_text"))
        .filter(key=text.lower())
        .first()
    )


def _write(
    rule: ShopRule, text: str, category: Category, preset: str, params: dict[str, Any]
) -> ShopRule:
    """One savepoint per write, so a unique violation never poisons the caller's transaction."""
    rule.match_text = text
    rule.category = category
    rule.preset = preset
    rule.params = params
    with transaction.atomic():
        rule.save()
    return rule


def delete_rule(rule: ShopRule) -> None:
    if rule.deleted_at is not None:
        return
    rule.deleted_at = timezone.now()
    rule.save(update_fields=["deleted_at", "updated_at"])


def touch(rule: ShopRule) -> None:
    rule.last_used_at = timezone.now()
    rule.save(update_fields=["last_used_at", "updated_at"])


def rule_from_memory(memory: MerchantMemory, member: Member) -> ShopRule:
    """Settings → "Make it a rule": the learned shop becomes an explicit rule (030)."""
    return save_rule(
        memory.group,
        member,
        match_text=memory.merchant_key,
        category=memory.category,
        preset=memory.preset,
        params=memory.params,
        upsert=True,
    )
