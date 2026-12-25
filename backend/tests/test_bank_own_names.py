"""Ticket 064 §3: my own names and account numbers → "Transfer between my own accounts"."""

import pytest

from importers.banks import own_names, review, shop_rules
from importers.models import OwnAccountName
from ledger.errors import LedgerError
from tests.export_kit import export_text
from tests.tipo_kit import line, make, rows_of, stage

pytestmark = pytest.mark.django_db

IBAN = "IT60 X054 2811 1010 0000 0123 456"
URL = "/api/account/own-names/"


def suggestion(world, text, *, profile=None, fmt=None, iban="", day=1):
    profile = profile or world.a
    fmt = fmt or make(profile)
    result = stage(world, line(text, iban=iban, day=day), fmt=fmt, profile=profile)
    (row,) = rows_of(result).values()
    return review.suggest(row)


def test_kamran_h_does_not_match_kamran_hotel(world):
    own_names.add_name(world.a, "Kamran H")
    hint = suggestion(world, "Kamran Hotel")
    assert (hint.decision, hint.skip_reason) == ("shared", "")


@pytest.mark.parametrize("text", ["Kamran H", "KAMRAN H.", "kamran   h", "Kämran-H"])
def test_kamran_h_matches_its_own_transfer(world, text):
    own_names.add_name(world.a, "Kamran H")
    hint = suggestion(world, text)
    assert (hint.decision, hint.skip_reason) == ("skip", "own_account")


def test_to_kamran_h_matches_only_when_added_that_way(world):
    own_names.add_name(world.a, "Kamran H")
    fmt = make(world.a)
    assert suggestion(world, "To Kamran H", fmt=fmt).skip_reason == ""
    own_names.add_name(world.a, "to KAMRAN H")
    assert suggestion(world, "To Kamran H", fmt=fmt, day=2).skip_reason == "own_account"


@pytest.mark.parametrize("written", [IBAN, IBAN.replace(" ", ""), IBAN.lower()])
def test_iban_in_a_hint_column_matches_with_and_without_spaces(world, written):
    own_names.add_name(world.a, IBAN)
    fmt = make(world.a, hint_columns=["IBAN beneficiario"])
    assert suggestion(world, "Bonifico", fmt=fmt, iban=written).skip_reason == "own_account"


def test_iban_in_an_unmapped_column_does_not_match(world):
    own_names.add_name(world.a, IBAN)
    assert suggestion(world, "Bonifico", iban=IBAN).skip_reason == ""


def test_ann_a_is_not_anna(world):
    own_names.add_name(world.a, "Ann A")
    assert suggestion(world, "Anna").skip_reason == ""


@pytest.mark.parametrize("text", ["", "   ", "***", "-"])
def test_own_name_empty_after_normalising_is_refused(world, api_a, text):
    res = api_a.post(URL, {"text": text}, format="json")
    assert (res.status_code, res.json()["code"]) == (400, "name_empty")
    assert not OwnAccountName.all_objects.exists()


def test_own_name_with_text_is_saved(world, api_a):
    res = api_a.post(URL, {"text": "  Ann   A "}, format="json")
    assert res.status_code == 201 and res.json()["text"] == "Ann A"


def test_too_long_a_name_is_refused_and_the_longest_saved(world):
    with pytest.raises(LedgerError) as exc:
        own_names.add_name(world.a, "x" * 101)
    assert exc.value.code == "invalid_name"
    assert own_names.add_name(world.a, "x" * 100).pk


def test_own_name_only_suggests_skip(world, api_a):
    own_names.add_name(world.a, "Ann A")
    row = rows_of(stage(world, line("Ann A"), fmt=make(world.a)))["Ann A"]
    assert row.status == "pending"
    base = f"/api/groups/{world.home.id}/bank-rows/"
    (shown,) = api_a.get(base).json()["rows"]
    assert shown["suggestion"]["decision"] == "skip"
    assert shown["suggestion"]["skip_reason"] == "own_account"
    assert shown["bulk_eligible"] is False
    item = {"row": row.id, "decision": "shared", "category": world.groceries.id}
    done = api_a.post(base + "resolve-chosen", {"items": [item]}, format="json").json()
    assert [c["row"] for c in done["created"]] == [row.id]


def test_a_known_shop_that_is_an_own_name_is_not_bulk_added(world):
    """History makes the row confident; the own name must still keep it out of bulk."""
    fmt = make(world.a)
    first = rows_of(stage(world, line("Ann A"), fmt=fmt))["Ann A"]
    review.resolve_row(first, first.uploaded_by, "shared")
    own_names.add_name(world.a, "Ann A")
    second = rows_of(stage(world, line("Ann A", "-20.00", day=2), fmt=fmt))["Ann A"]
    result = review.resolve_many(world.home, second.uploaded_by, [second.id])
    assert [r.code for r in result.refused] == ["suggested_skip"]


def test_own_names_apply_only_to_the_uploaders_rows(world, api_b):
    """A partner's payment to me is a real payment, and my names never reach their page."""
    own_names.add_name(world.a, "Kamran H")
    hint = suggestion(world, "Kamran H", profile=world.b)
    assert (hint.decision, hint.skip_reason) == ("shared", "")
    (row,) = api_b.get(f"/api/groups/{world.home.id}/bank-rows/").json()["rows"]
    assert row["suggestion"]["skip_reason"] is None


def test_the_same_name_applies_to_the_owners_own_row(world):
    own_names.add_name(world.a, "Kamran H")
    assert suggestion(world, "Kamran H", profile=world.a).skip_reason == "own_account"


def test_own_names_are_private(world, api_b):
    name = own_names.add_name(world.a, "Ann A")
    assert api_b.get(URL).json() == []
    assert api_b.delete(f"{URL}{name.id}/").status_code == 404
    assert OwnAccountName.objects.filter(pk=name.pk).exists()


def test_owner_lists_adds_and_removes(world, api_a):
    first = api_a.post(URL, {"text": "Ann A"}, format="json").json()
    again = api_a.post(URL, {"text": "ANN A."}, format="json").json()
    assert again["id"] == first["id"]
    assert api_a.get(URL).json() == [{"id": first["id"], "text": "Ann A"}]
    assert api_a.delete(f"{URL}{first['id']}/").status_code == 204
    assert api_a.get(URL).json() == []
    assert api_a.post(URL, {"text": "Ann A"}, format="json").status_code == 201


def test_own_names_are_in_my_data_export_only(world, api_a):
    own_names.add_name(world.a, IBAN)
    own_names.add_name(world.b, "Bea B")
    body = export_text(api_a.get("/api/account/export")).decode()
    assert IBAN in body and "Bea B" not in body


def add_rule(world, text):
    me = world.member(world.a, world.home)
    return shop_rules.save_rule(
        world.home, me, match_text=text, category=world.groceries, preset="equal"
    )


@pytest.mark.parametrize(
    ("exact", "skip", "own", "expected"),
    [
        (True, False, True, ("shared", "")),
        (False, True, True, ("skip", "always_skip")),
        (False, False, True, ("skip", "own_account")),
        (False, False, False, ("shared", "")),
    ],
)
def test_suggestion_order(world, exact, skip, own, expected):
    """Exact add rule, always-skip, own name, containing add rule ("Transfer", always there)."""
    text = "Transfer Ann A"
    add_rule(world, "Transfer")
    row = rows_of(stage(world, line(text), fmt=make(world.a)))[text]
    if own:
        own_names.add_name(world.a, text)
    if skip:
        shop_rules.save_skip_rule(world.home, row.uploaded_by, text)
    if exact:
        add_rule(world, text)
    hint = review.suggest(row)
    assert (hint.decision, hint.skip_reason) == expected
