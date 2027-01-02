"""070: receipts through the API and the daily job."""

import datetime
import fcntl
import hashlib
import io
import json
import re
import uuid

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from PIL import Image

from importers.models import PendingBankRow
from ledger.api import receipt_views
from ledger.models import Expense, Group, Receipt
from ledger.services import expenses, groups, receipts
from ledger.services.expenses import delete_expense
from sharelo import headers
from tests.receipts_kit import PDF, body, corners, encoded, exif, photo, picture, upload
from tests.source_scan import Source, backend_sources
from tests.test_api_races import race, status_and_code
from tests.test_bank_resolve_chosen import bank_row
from tests.test_receipt_images import REFUSED

pytestmark = pytest.mark.django_db
DAY = datetime.timedelta(days=1)


@pytest.fixture
def expense(world) -> Expense:
    return make_expense(world, world.rome)


def make_expense(world, group, description="Taxi", **over) -> Expense:
    payer = world.member(world.a, group).id
    return expenses.create_expense(
        group,
        description=description,
        amount_cents=1000,
        currency=group.currency,
        date=datetime.date(2026, 10, 1),
        category=world.groceries,
        payers={payer: 1000},
        splits={payer: 1000},
        split_type="personal",
        **over,
    )


def url(expense: Expense, receipt_id=None) -> str:
    base = f"/api/groups/{expense.group_id}/expenses/{expense.id}/receipts/"
    return base if receipt_id is None else f"{base}{receipt_id}/"


def add(client, expense: Expense, raw: bytes | None = None, **kw) -> dict:
    r = upload(client, expense.group_id, expense.id, raw or photo(), **kw)
    assert r.status_code == 201, r.content
    return r.json()


def files() -> list[str]:
    """Everything in the folder but the lock, half-written files included."""
    folder = settings.RECEIPTS_DIR
    return sorted(p.name for p in folder.iterdir() if p.name != ".lock") if folder.exists() else []


# ---- adding ----


def test_a_photo_and_a_pdf_are_stored_and_listed_with_the_expense(api_a, expense):
    first = add(api_a, expense, name="menu.txt")  # the name says nothing
    second = add(api_a, expense, PDF, name="bill.jpg")
    assert first == {**first, "kind": "photo", "width": 80, "height": 60}
    assert second == {**second, "kind": "pdf", "bytes": len(PDF), "width": None, "height": None}
    assert body(api_a.get(url(expense, second["id"]))) == PDF
    listed = api_a.get(f"/api/groups/{expense.group_id}/expenses/").json()["results"][0]
    assert listed["receipts"] == [first, second]
    for row in Receipt.objects.all():
        data = receipts.path_of(row).read_bytes()
        assert (row.bytes, row.sha256) == (len(data), hashlib.sha256(data).hexdigest())
    assert len(files()) == 2


@pytest.mark.parametrize("raw", REFUSED.values(), ids=list(REFUSED))
def test_a_refused_file_leaves_nothing_behind(api_a, expense, raw):
    r = upload(api_a, expense.group_id, expense.id, raw, name="photo.jpg")
    assert (r.status_code, r.json()["code"]) == (400, "file_type_not_supported")
    assert files() == [] and not Receipt.all_objects.exists()


def test_an_empty_file_and_a_missing_upload_id_are_refused(api_a, expense):
    assert upload(api_a, expense.group_id, expense.id, b"").status_code == 400
    r = api_a.post(url(expense), {"file": io.BytesIO(photo())}, format="multipart")
    assert r.status_code == 400
    assert files() == []


def test_a_sideways_photo_is_served_upright(api_a, expense):
    held = encoded(picture().transpose(Image.Transpose.ROTATE_90), quality=95, exif=exif(6))
    made = add(api_a, expense, held)
    assert (made["width"], made["height"]) == (80, 60)
    for way in ("", "?size=preview"):
        im = Image.open(io.BytesIO(body(api_a.get(url(expense, made["id"]) + way))))
        assert corners(im) == [0, 1, 2, 3]


def pdf_of(size: int) -> bytes:
    return PDF[:9] + b"%" * (size - len(PDF)) + PDF[9:]


def test_exactly_10_mib_passes_and_one_byte_more_is_413(api_a, expense):
    assert receipts.MAX_FILE_BYTES == 10_485_760
    r = upload(api_a, expense.group_id, expense.id, pdf_of(10_485_761))
    assert (r.status_code, r.json()["code"]) == (413, "file_too_large")
    assert files() == []
    assert add(api_a, expense, pdf_of(10_485_760))["bytes"] == 10_485_760


def test_a_larger_body_is_413_before_the_view_and_only_this_route_has_room(
    api_a, expense, monkeypatch
):
    assert headers.MAX_RECEIPT_BODY_BYTES == receipts.MAX_FILE_BYTES + receipts.MULTIPART_BYTES

    def ran(*args, **kwargs):
        raise AssertionError("the view ran")

    monkeypatch.setattr(receipt_views.ReceiptListView, "post", ran)
    r = upload(api_a, expense.group_id, expense.id, pdf_of(10_551_296))  # plus its wrapping
    assert (r.status_code, r.json()["code"]) == (413, "file_too_large")
    with pytest.raises(AssertionError, match="the view ran"):
        upload(api_a, expense.group_id, expense.id, pdf_of(10_485_761))
    for other in (f"/api/groups/{expense.group_id}/bank-imports/", url(expense, uuid.uuid4())):
        r = api_a.post(other, {"file": io.BytesIO(b"x" * (5 * 1024 * 1024))}, format="multipart")
        assert r.status_code == 413, other


def test_a_sixth_receipt_is_refused_until_one_is_removed(api_a, expense):
    made = [add(api_a, expense) for _ in range(5)]
    r = upload(api_a, expense.group_id, expense.id, photo())
    assert (r.status_code, r.json()["code"]) == (409, "too_many_receipts")
    assert len(files()) == 5
    assert api_a.delete(url(expense, made[0]["id"])).status_code == 204
    add(api_a, expense)


class Disk:
    def __init__(self, free):
        self.free = free


def test_a_nearly_full_disk_refuses_files(api_a, expense, monkeypatch):
    monkeypatch.setattr(receipts.shutil, "disk_usage", lambda p: Disk(2 * 1024**3 - 1))
    r = upload(api_a, expense.group_id, expense.id, photo())
    assert (r.status_code, r.json()["code"]) == (507, "storage_full")
    assert files() == [] and not Receipt.all_objects.exists()
    monkeypatch.setattr(receipts.shutil, "disk_usage", lambda p: Disk(2 * 1024**3))
    add(api_a, expense)


def test_a_database_error_after_the_file_is_written_leaves_no_file(api_a, expense, monkeypatch):
    def broken(**kwargs):
        assert len(files()) == 1
        raise RuntimeError("no database")

    monkeypatch.setattr(Receipt.objects, "create", broken)
    api_a.raise_request_exception = False
    assert upload(api_a, expense.group_id, expense.id, photo()).status_code == 500
    assert files() == []


# ---- the same upload again ----


def test_the_same_upload_id_is_stored_once(api_a, expense):
    again = uuid.uuid4()
    first = add(api_a, expense, upload_id=again)
    r = upload(api_a, expense.group_id, expense.id, photo(), upload_id=again)
    assert (r.status_code, r.json()) == (200, first)
    assert len(files()) == 1
    # Five are there: the repeated one is still answered, not counted as a sixth.
    for _ in range(4):
        add(api_a, expense)
    r = upload(api_a, expense.group_id, expense.id, photo(), upload_id=again)
    assert (r.status_code, r.json()) == (200, first)


def test_the_same_upload_id_after_a_removal_is_a_new_upload(api_a, expense):
    again = uuid.uuid4()
    first = add(api_a, expense, upload_id=again)
    api_a.delete(url(expense, first["id"]))
    assert add(api_a, expense, upload_id=again)["id"] != first["id"]


def test_an_upload_id_used_elsewhere_reveals_nothing(world, api_a, api_b, api_c, expense):
    """The id counts within one expense: whoever knows it learns nothing about the first."""
    known = uuid.uuid4()
    first = add(api_a, expense, encoded(picture(120, 100)), upload_id=known)
    row = Receipt.objects.get()
    secrets = (first["id"], row.file_name, row.sha256)
    sizes = {str(row.bytes), "120", "100"}

    # Another group, by somebody who was never in the first one.
    cee = groups.create_group(world.c, "Cee", "EUR")
    other = expenses.create_expense(
        cee,
        description="Own",
        amount_cents=100,
        currency="EUR",
        date=datetime.date(2026, 10, 1),
        category=world.groceries,
        payers={world.member(world.c, cee).id: 100},
        splits={world.member(world.c, cee).id: 100},
        split_type="personal",
    )
    r = upload(api_c, cee.id, other.id, photo(), upload_id=known)
    assert r.status_code == 201
    told = r.content.decode()
    assert [s for s in secrets if s in told] == []
    # Whole numbers only: the new receipt's random id may hold the digits of a size by chance.
    assert not sizes & set(re.findall(r"(?<![\w.:-])\d+(?![\w.:-])", told))
    assert sizes & set(re.findall(r"(?<![\w.:-])\d+(?![\w.:-])", json.dumps(first)))
    assert body(api_c.get(url(other, r.json()["id"]))) != body(api_a.get(url(expense, first["id"])))

    # Another expense of the same group, and the group after its access ended.
    r = upload(api_a, expense.group_id, make_expense(world, world.rome).id, photo(), "r", known)
    assert r.status_code == 201 and r.json()["id"] != first["id"]
    b_rome = world.member(world.b, world.rome)
    groups.end_access(world.rome, world.member(world.a, world.rome), b_rome.id)
    r = upload(api_b, expense.group_id, expense.id, photo(), upload_id=known)
    gone = upload(api_b, 999999, 1, photo(), upload_id=known)
    assert (r.status_code, r.content) == (404, gone.content)


def test_an_expense_of_another_group_takes_and_shows_no_file(world, api_a, expense):
    """The group in the address is one I am in, the expense is not in it."""
    made = add(api_a, expense)
    home = f"/api/groups/{world.home.id}/expenses/{expense.id}/receipts/"
    assert upload(api_a, world.home.id, expense.id, photo()).status_code == 404
    assert api_a.get(f"{home}{made['id']}/").status_code == 404
    assert api_a.delete(f"{home}{made['id']}/").status_code == 404
    sibling = make_expense(world, world.rome)
    assert api_a.get(url(sibling, made["id"])).status_code == 404
    assert api_a.get(url(expense, made["id"])).status_code == 200


# ---- reading ----


def test_headers_of_a_photo_and_of_a_pdf(api_a, expense):
    expense.description = "Caffè «Zoë» / 2×\r\nX: 1"
    expense.save()
    a_photo, a_pdf = add(api_a, expense), add(api_a, expense, PDF)
    r = api_a.get(url(expense, a_photo["id"]))
    assert r["Content-Type"] == "image/jpeg"
    assert r["Content-Disposition"] == 'inline; filename="receipt"'  # not the name on the disk
    for answer in (r, api_a.get(url(expense, a_pdf["id"]))):
        assert answer["Cache-Control"] == "no-store"
        assert answer["X-Content-Type-Options"] == "nosniff"
    r = api_a.get(url(expense, a_photo["id"]) + "?download=1")
    name = "2026-10-01-caffe-zoe-2-x-1-1.jpg"
    assert r["Content-Disposition"] == f'attachment; filename="{name}"'
    # A PDF is a download whether it is asked for or not.
    for way in ("", "?download=0", "?download=1"):
        r = api_a.get(url(expense, a_pdf["id"]) + way)
        assert r["Content-Type"] == "application/pdf"
        assert r["Content-Disposition"].startswith("attachment; ")
    r = api_a.get(url(expense, a_pdf["id"]) + "?size=preview")
    assert (r.status_code, r.json()["code"]) == (400, "invalid_parameter")


def test_a_lost_file_is_a_404_of_its_own_and_logged(api_a, expense, caplog):
    made = add(api_a, expense)
    row = Receipt.objects.get()
    receipts.path_of(row).unlink()
    r = api_a.get(url(expense, made["id"]))
    assert (r.status_code, r.json()["code"]) == (404, "receipt_file_missing")
    assert f"receipt {row.pk}: its file is missing" in caplog.text


# ---- list, filter, storage ----


def test_the_filter_counts_only_expenses_with_a_live_receipt(world, api_a):
    with_one, removed, _ = (make_expense(world, world.rome, d) for d in ("One", "Gone", "None"))
    add(api_a, with_one)
    add(api_a, with_one)
    api_a.delete(url(removed, add(api_a, removed)["id"]))
    rows = f"/api/groups/{world.rome.id}/expenses/"
    found = api_a.get(f"{rows}?has_receipt=1").json()
    assert [e["description"] for e in found["results"]] == ["One"]
    assert (found["count"], found["summary"]["total_cents"]) == (1, 1000)
    for way in ("", "?has_receipt=0"):
        assert api_a.get(rows + way).json()["count"] == 3
    assert api_a.get(f"{rows}?has_receipt=yes").status_code == 400
    home = api_a.get("/api/home/expenses/?has_receipt=1").json()
    assert [e["description"] for e in home["results"]] == ["One"]
    assert len(home["results"][0]["receipts"]) == 2
    assert api_a.get("/api/home/expenses/").json()["count"] >= 3


def test_group_settings_show_what_the_files_take(world, api_a, expense):
    def shown():
        return api_a.get(f"/api/groups/{world.rome.id}/").json()["receipt_storage"]

    assert shown() == {"files": 0, "bytes": 0, "deleted_bytes": 0}
    a, b, c = (add(api_a, expense, pdf_of(n)) for n in (1000, 200, 60))
    other = make_expense(world, world.rome)
    add(api_a, other, pdf_of(4000))
    add(api_a, make_expense(world, world.home), pdf_of(50_000))  # another group
    assert shown() == {"files": 4, "bytes": 5260, "deleted_bytes": 0}
    api_a.delete(url(expense, b["id"]))
    delete_expense(other)
    assert shown() == {"files": 2, "bytes": 1060, "deleted_bytes": 4200}


# ---- hidden, back, erased ----


def test_a_deleted_expense_hides_its_receipts_at_once(api_a, expense):
    made = add(api_a, expense)
    assert api_a.delete(f"/api/groups/{expense.group_id}/expenses/{expense.id}/").status_code == 204
    assert api_a.get(url(expense, made["id"])).status_code == 404
    assert api_a.delete(url(expense, made["id"])).status_code == 404
    assert upload(api_a, expense.group_id, expense.id, photo()).status_code == 404
    assert len(files()) == 1


WAYS_BACK = {
    "resolve": lambda row, cat: (
        f"{row.id}/resolve",
        {"decision": "shared", "category": cat, "preset": "equal"},
    ),
    "resolve-suggested": lambda row, cat: ("resolve-suggested", {"row_ids": [row.id]}),
    "resolve-chosen": lambda row, cat: (
        "resolve-chosen",
        {"items": [{"row": row.id, "decision": "shared", "category": cat, "preset": "equal"}]},
    ),
}


@pytest.mark.parametrize("way", WAYS_BACK)
def test_receipts_return_with_a_bank_row_decided_again(world, api_a, way):
    from importers.banks import shop_rules

    me = world.member(world.a, world.home)
    shop_rules.save_rule(
        world.home, me, match_text="Bakery", category=world.groceries, preset="equal"
    )
    row = bank_row(world, text="BAKERY")
    base = f"/api/groups/{world.home.id}/bank-rows/"
    path, payload = WAYS_BACK["resolve"](row, world.groceries.id)
    assert api_a.post(base + path, payload, format="json").status_code == 200
    expense = Expense.objects.get(group=world.home)
    kept, removed = add(api_a, expense), add(api_a, expense)
    before = body(api_a.get(url(expense, kept["id"])))
    api_a.delete(url(expense, removed["id"]))

    assert api_a.post(f"{base}{row.id}/undo").status_code == 200
    assert api_a.get(url(expense, kept["id"])).status_code == 404
    path, payload = WAYS_BACK[way](row, world.groceries.id)
    r = api_a.post(base + path, payload, format="json")
    assert r.status_code == 200, r.content

    assert Expense.objects.get(group=world.home).id == expense.id
    assert body(api_a.get(url(expense, kept["id"]))) == before
    assert api_a.get(url(expense, removed["id"])).status_code == 404


def test_receipts_do_not_follow_a_payment_that_was_split_differently(world, api_a):
    from tests import test_importers_bank_split_payments as pay

    me = world.member(world.a, world.home)
    pay.stage(world, me, pay.make_format(world.a, "wise_split"))
    # Both parts in the group's own currency, so no rate is needed.
    lead = pay.lead_of(world, me, pay.VND_REF)
    parts = PendingBankRow.objects.filter(payment_key=lead.payment_key)
    parts.update(currency="EUR", shop_amount_cents=None, shop_currency="")
    base = f"/api/groups/{world.home.id}/bank-rows/"
    choice = {"decision": "shared", "category": world.groceries.id, "preset": "equal"}
    r = api_a.post(f"{base}{lead.id}/resolve", choice, format="json")
    assert r.status_code == 200, r.content
    merged = Expense.objects.get(group=world.home)
    made = add(api_a, merged)
    assert api_a.post(f"{base}{lead.id}/undo").status_code == 200
    assert api_a.post(f"{base}{lead.id}/split").status_code == 200
    for part in parts.order_by("payment_part"):
        r = api_a.post(f"{base}{part.id}/resolve", choice, format="json")
        assert r.status_code == 200, r.content
    now = Expense.objects.filter(group=world.home)
    assert now.count() == 2 and merged.id not in now.values_list("id", flat=True)
    assert not Receipt.objects.filter(expense__in=now).exists()
    assert api_a.get(url(merged, made["id"])).status_code == 404


def restores(source: Source) -> list[str]:
    """Lines that could clear an expense's `deleted_at`: an assignment, a keyword or a dict entry of
    None, whatever it is called on. Models other than Expense are named in ELSEWHERE."""
    pattern = r"""(\bdeleted_at\s*=\s*None\b|["']deleted_at["']\s*(:|,)\s*None\b)"""
    return [
        f"{source.path}: {line.strip()}"
        for line in source.text.splitlines()
        if re.search(pattern, line)
    ]


# The one way back (docs/specs/070.md §5). A new one must bring the receipts back too, or say
# why not, before it is added here.
THE_WAY_BACK = [
    "ledger/services/expenses.py: expense.deleted_at = None",
    # 095: a row of the list that is on a receipt was bought after all.
    "pantry/services/pantry.py: "
    "todo.set_row(row, ticked_at=ticked, finished_at=todo.now, deleted_at=None)",
    # 094: packs at home, which have no receipts.
    "pantry/services/pantry.py: "
    "todo.set_pack(pack, used_up_at=None, deleted_at=None, listed=False)",
    # 093: rows of a shopping list, the same.
    "pantry/services/shopping.py: "
    "todo.set_row(row, ticked_at=row.ticked_at or todo.now, deleted_at=None)",
    "pantry/services/shopping.py: todo.set_row(row, deleted_at=None)",
]


def test_an_expense_comes_back_in_one_place_only():
    assert [r for s in backend_sources() for r in restores(s)] == THE_WAY_BACK


@pytest.mark.parametrize(
    "code",
    [
        "e.deleted_at = None",
        "Expense.all_objects.filter(pk=1).update(deleted_at=None)",
        "Expense.all_objects.update(**{'deleted_at': None})",
        "setattr(e, 'deleted_at', None)",
        "Expense.all_objects.update(\n    deleted_at=None,\n)",
    ],
)
def test_the_guard_sees_a_planted_way_back(code):
    assert len(restores(Source("importers/new.py", code))) == 1


@pytest.mark.parametrize("what", ["expense", "receipt"])
def test_files_go_after_30_days_and_not_before(world, api_a, expense, what):
    now = timezone.now()
    made = add(api_a, expense)
    keep = add(api_a, make_expense(world, world.rome, "Kept"))
    long_ago = now - 400 * DAY
    Receipt.all_objects.update(created_at=long_ago)  # the age of the file does not count
    if what == "expense":
        delete_expense(expense)
        Expense.all_objects.filter(pk=expense.pk).update(deleted_at=now - 30 * DAY)
    else:
        Receipt.objects.filter(public_id=made["id"]).update(deleted_at=now - 30 * DAY)
    assert receipts.erase_due(now - datetime.timedelta(seconds=1)) == 0
    assert len(files()) == 2
    assert receipts.erase_due(now) == 1
    assert [str(r.public_id) for r in Receipt.all_objects.all()] == [keep["id"]]
    assert files() == [Receipt.objects.get().file_name]


def test_an_erase_that_stopped_half_way_is_finished_the_next_day(api_a, expense, monkeypatch):
    add(api_a, expense)
    row = Receipt.objects.get()
    later = timezone.now() + 31 * DAY
    receipts.remove_receipt(row)
    monkeypatch.setattr(Receipt, "delete", lambda self: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        receipts.erase_due(later)
    monkeypatch.undo()
    settings.RECEIPTS_DIR.mkdir(exist_ok=True)
    assert Receipt.all_objects.filter(pk=row.pk).exists()
    assert receipts.erase_due(later) == 1
    assert not Receipt.all_objects.exists()


def test_nothing_is_erased_while_a_backup_holds_the_lock(api_a, expense):
    add(api_a, expense)
    receipts.remove_receipt(Receipt.objects.get())
    later = timezone.now() + 31 * DAY
    with (receipts.folder() / ".lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert receipts.erase_due(later) is None
        assert len(files()) == 1
    assert receipts.erase_due(later) == 1


def test_a_file_nobody_names_is_counted_and_never_removed(api_a, expense):
    add(api_a, expense)
    stray = receipts.folder() / f"{uuid.uuid4()}.jpg"
    stray.write_bytes(b"x")
    assert receipts.unknown_files() == 1
    receipts.erase_due(timezone.now() + 400 * DAY)
    assert stray.exists() and len(files()) == 2


@pytest.mark.django_db
def test_the_daily_job_erases_and_a_failure_does_not_stop_it(
    api_a, expense, monkeypatch, capsys, settings
):
    from ledger.management.commands import run_daily
    from ledger.models import JobRun

    settings.HC_DAILY_URL = ""
    monkeypatch.setattr(run_daily, "fetch_ecb_rates", lambda: 0)
    add(api_a, expense)
    Receipt.objects.update(deleted_at=timezone.now() - 31 * DAY)
    real = receipts.erase_due
    monkeypatch.setattr(receipts, "erase_due", lambda now: 1 / 0)
    call_command("run_daily")
    assert "erasing receipts failed" in capsys.readouterr().out
    assert JobRun.objects.filter(name="run_daily").exists() and len(files()) == 1
    monkeypatch.setattr(receipts, "erase_due", real)
    call_command("run_daily")
    assert "receipts erased: 1" in capsys.readouterr().out
    assert files() == []


def test_a_purged_group_loses_its_files_and_a_shared_group_keeps_them(world, api_a, expense):
    diary = groups.create_group(world.a, "Diary", "EUR")
    mine = make_expense(world, diary)
    made = add(api_a, mine)
    kept = add(api_a, expense)
    groups.purge_group(diary)
    assert not Group.objects.filter(pk=diary.pk).exists()
    assert Receipt.all_objects.get(public_id=made["id"]).expense_id is None
    assert api_a.get(url(mine, made["id"])).status_code == 404
    assert receipts.erase_due(timezone.now()) == 1  # at once, not after 30 days
    assert files() == [Receipt.objects.get(public_id=kept["id"]).file_name]
    assert api_a.get(url(expense, kept["id"])).status_code == 200


def test_every_model_pointing_at_an_expense_has_a_decided_purge():
    from django.apps import apps
    from django.db import models

    found = {
        f"{m.__name__}.{f.name}": f.remote_field.on_delete.__name__
        for m in apps.get_models()
        for f in m._meta.get_fields()
        if isinstance(f, models.ForeignKey) and f.related_model is Expense
    }
    assert found == {
        "ExpensePayer.expense": "CASCADE",
        "ExpenseSplit.expense": "CASCADE",
        "PendingBankRow.expense": "PROTECT",  # its own rows are purged before
        "Receipt.expense": "SET_NULL",  # the daily job then erases file and row
    }


# ---- two at once ----


@pytest.mark.serial
@pytest.mark.django_db(transaction=True, serialized_rollback=True)
class TestRaces:
    def test_two_uploads_at_once_never_make_six(self, world, api_a, expense):
        for _ in range(4):
            add(api_a, expense)
        clients = [world.login(world.a) for _ in range(2)]
        outcomes = race(
            [
                lambda c=c: status_and_code(upload(c, expense.group_id, expense.id, photo()))
                for c in clients
            ]
        )
        assert sorted(outcomes) == [(201, None), (409, "too_many_receipts")]
        assert len(files()) == Receipt.objects.count() == 5

    def test_the_same_upload_twice_at_once_is_one_receipt(self, world, expense):
        clients = [world.login(world.a) for _ in range(4)]
        same = uuid.uuid4()

        def send(c):
            r = upload(c, expense.group_id, expense.id, photo(), upload_id=same)
            return r.status_code, r.json()["id"]

        outcomes = race([lambda c=c: send(c) for c in clients])
        assert sorted(status for status, _ in outcomes) == [200, 200, 200, 201]
        assert len({i for _, i in outcomes}) == 1
        assert len(files()) == Receipt.objects.count() == 1

    def test_restore_and_erase_at_once_leave_no_row_without_its_file(self, world, api_a):
        """Either the expense comes back with its files, or it comes back without the rows."""
        for _ in range(6):
            expense = make_expense(world, world.rome)
            add(api_a, expense)
            row = Receipt.objects.get(expense=expense)
            delete_expense(expense)
            now = timezone.now()
            Expense.all_objects.filter(pk=expense.pk).update(deleted_at=now - 30 * DAY)
            gone = Expense.all_objects.get(pk=expense.pk)

            def bring_back(gone=gone):
                expenses.revive_expense_from_preset(
                    gone,
                    preset="personal",
                    payer_id=world.member(world.a, world.rome).id,
                    description="Taxi",
                    date=gone.date,
                    category=world.groceries,
                    amount_cents=1000,
                )
                return "back"

            outcomes = race([bring_back, lambda now=now: receipts.erase_due(now)])
            assert "back" in outcomes and not any(isinstance(o, tuple) for o in outcomes)
            assert Expense.objects.filter(pk=expense.pk).exists()
            there = Receipt.objects.filter(pk=row.pk).exists()
            assert receipts.path_of(row).exists() is there
        assert connection.vendor == "postgresql"
