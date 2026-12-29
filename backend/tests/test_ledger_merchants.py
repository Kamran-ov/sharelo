import datetime

import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from ledger.models import Category, Expense, Group, Member, MerchantMemory
from ledger.services import merchants
from ledger.services.expenses import create_expense_from_preset
from ledger.services.merchants import MAX_KEY_LENGTH, learn, lookup, merchant_key

EXAMPLES = [
    ("ESSELUNGA SPA 4417 MILANO", "esselunga"),
    ("Esselunga S.p.A. 0921", "esselunga"),
    ("Esselunga", "esselunga"),
    ("ESSELUNGA MILANO", "esselunga"),
    ("SUMUP *BAR ROSSI", "bar rossi"),
    ("SumUp  *Bar Rossi 12/03", "bar rossi"),
    ("ZETTLE_*CAFFE NERO", "caffe nero"),
    ("Zettle_*Caffè Nero LONDON GB", "caffe nero"),
    ("PAYPAL *SPOTIFY", "spotify"),
    ("PayPal *Spotify 35314369001", "spotify"),
    ("SQ *BLUE BOTTLE", "blue bottle"),
    ("IZ *GELATERIA LA ROMANA", "gelateria la romana"),
    ("CONAD 12/03 TORINO IT", "conad"),
    ("Conad Superstore 2026-11-02", "conad superstore"),
    ("Amazon.it*AB12CD", "amazonit"),
    ("AMAZON.IT*7Y3K92LP0", "amazonit"),
    ("Farmacia Centrale", "farmacia centrale"),
    ("FARMACIA CENTRALE SRL ROMA", "farmacia centrale"),
    ("Trenitalia S.p.A. Roma IT", "trenitalia"),
    ("UBER *TRIP HELP.UBER.COM", "uber trip helpubercom"),
    ("Lidl Italia S.r.l. 1123 BERGAMO", "lidl italia"),
    ("IKEA Italia Retail Srl", "ikea italia retail"),
    ("MCDONALD'S 4417", "mcdonald s"),
    ("Carrefour Express #0042 Milano", "carrefour express"),
    ("SP OTTICA", "sp ottica"),  # no star: a real shop name, not the processor prefix
    ("Tesco Stores Ltd London GB", "tesco stores"),
    ("Coop Lombardia scarl", "coop lombardia scarl"),
    ("Pam Panorama 535577******4417", "pam panorama"),
    # Step 4's cost on brands with a digit, pinned (plan review round 1).
    ("O2", "o2"),
    ("7-ELEVEN 4417", "eleven"),
    ("CARREFOUR24 MARKET 123", "market"),
]


@pytest.mark.parametrize(("text", "key"), EXAMPLES)
def test_merchant_key_examples(text, key):
    assert merchant_key(text) == key


def test_merchant_key_strips_card_numbers():
    # KEY (030): a masked card number glued to the shop line is not part of the shop.
    assert merchant_key("ESSELUNGA 535577******4417") == "esselunga"


# Ticket 034 edge cases, each from the module's documented steps.
EDGE_CASES = [
    ("", ""),  # blank text has no shop; top shops and memory leave "" out
    ("   \t\n", ""),
    ("Café Ñandú", "cafe nandu"),
    ("Straße", "strasse"),
    ("SRL", "srl"),  # only a legal form: never the last token
    ("MILANO", "milano"),  # only a city
    ("IT", "it"),  # only a country code
    ("Bar Milano", "bar"),  # a shop named after its city loses the city (step 5's cost)
    ("Esselunga SPA MILANO IT", "esselunga"),
    ("Bar\tRossi\n", "bar rossi"),
    ("12/03", "12/03"),  # nothing left after step 4: the plain text
    ("SUMUP *", "sumup *"),
]


@pytest.mark.parametrize(("text", "key"), EDGE_CASES)
def test_merchant_key_edge_cases(text, key):
    assert merchant_key(text) == key


def test_merchant_key_is_case_insensitive():
    assert merchant_key("ESSELUNGA") == merchant_key("esselunga") == merchant_key("EsSeLuNgA")


def test_merchant_key_fits_both_key_columns():
    # KEY-style guard (034): NFKD lengthens text, so a 300-char description became a 600-char key.
    assert MAX_KEY_LENGTH == MerchantMemory._meta.get_field("merchant_key").max_length
    assert MAX_KEY_LENGTH <= Expense._meta.get_field("merchant_key").max_length
    assert len(merchant_key("ß" * 300)) == MAX_KEY_LENGTH
    assert len(merchant_key("Shop " + "x" * 5000)) == MAX_KEY_LENGTH
    assert merchant_key("Esselunga " + "a" * 195 + " b") == "esselunga " + "a" * 190


def test_expense_with_a_long_folding_description_is_saved(expense_kwargs, group):
    from ledger.services import expenses

    expense = expenses.create_expense(group, **{**expense_kwargs, "description": "ß" * 300})
    assert len(expense.merchant_key) == MAX_KEY_LENGTH


def test_learning_a_long_bank_text_is_saved(group, category):
    memory = learn(
        group, text="Shop " + "x" * 250, description="Shop", category=category, preset="equal"
    )
    assert len(memory.merchant_key) == MAX_KEY_LENGTH
    assert lookup(group, "Shop " + "x" * 250) == memory


def test_merchant_key_is_never_empty():
    assert merchant_key("1234 5678") == "1234 5678"
    assert merchant_key("SPA") == "spa"


@pytest.fixture
def pair(db):
    group = Group.objects.create(name="Home", currency="EUR")
    alice = Member.objects.create(group=group, display_name="Alice")
    bea = Member.objects.create(group=group, display_name="Bea")
    return group, alice, bea


@pytest.fixture
def cats(db):
    return {
        "groceries": Category.objects.get(name="Groceries"),
        "dining": Category.objects.get(name="Dining out"),
    }


def manual(group, payer, description, category, source="manual"):
    return create_expense_from_preset(
        group,
        preset="equal",
        payer_id=payer.id,
        params={},
        description=description,
        amount_cents=1000,
        currency="EUR",
        date=datetime.date(2026, 11, 2),
        category=category,
        source=source,
    )


def remember(group, category, text="ESSELUNGA SPA 4417 MILANO", preset="percentage", params=None):
    return merchants.learn(
        group,
        text=text,
        description="Mercado",
        category=category,
        preset=preset,
        params=params if params is not None else {"basis_points": {"1": 5000}},
    )


def test_manual_expense_matching_known_merchant_updates_memory(pair, cats):
    group, alice, _ = pair
    memory = remember(group, cats["groceries"])
    manual(group, alice, "Esselunga S.p.A.", cats["dining"])
    memory.refresh_from_db()
    assert (memory.description, memory.category, memory.times_used) == (
        "Esselunga S.p.A.",
        cats["dining"],
        2,
    )
    # A manual expense has no preset params: the split stays the decided one.
    assert (memory.preset, memory.params) == ("percentage", {"basis_points": {"1": 5000}})


def test_manual_expense_with_unknown_merchant_learns_nothing(pair, cats):
    group, alice, _ = pair
    manual(group, alice, "Esselunga", cats["groceries"])
    assert not MerchantMemory.all_objects.exists()


def test_recurring_expense_does_not_learn(pair, cats):
    group, alice, _ = pair
    memory = remember(group, cats["groceries"])
    manual(group, alice, "Esselunga", cats["dining"], source="recurring")
    memory.refresh_from_db()
    assert (memory.category, memory.times_used) == (cats["groceries"], 1)


def test_learn_updates_the_live_memory_with_the_latest_choice(pair, cats):
    group, _, _ = pair
    first = remember(group, cats["groceries"])
    second = merchants.learn(
        group,
        text="Esselunga S.p.A. 0921",
        description="Supermarket",
        category=cats["dining"],
        preset="equal",
        params={},
    )
    assert second.pk == first.pk
    assert (second.description, second.category, second.preset, second.times_used) == (
        "Supermarket",
        cats["dining"],
        "equal",
        2,
    )


def test_forgotten_memory_is_hidden_and_next_choice_starts_at_one(pair, cats):
    group, _, _ = pair
    old = remember(group, cats["groceries"])
    remember(group, cats["groceries"])
    merchants.forget(old)
    assert merchants.lookup(group, "Esselunga") is None
    fresh = remember(group, cats["dining"], preset="equal", params={})
    assert fresh.pk != old.pk
    assert (fresh.times_used, fresh.category) == (1, cats["dining"])
    assert MerchantMemory.all_objects.get(pk=old.pk).times_used == 2


def test_one_live_memory_per_merchant_per_group(pair, cats):
    group, _, _ = pair
    first = remember(group, cats["groceries"])
    values = {
        "group": group,
        "merchant_key": "esselunga",
        "description": "x",
        "category": cats["groceries"],
        "preset": "equal",
        "last_used_at": timezone.now(),
    }
    with pytest.raises(IntegrityError), transaction.atomic():
        MerchantMemory.objects.create(**values)
    merchants.forget(first)
    MerchantMemory.objects.create(**values)  # a forgotten one does not block
    other = Group.objects.create(name="Trip", currency="EUR")
    MerchantMemory.objects.create(**{**values, "group": other})  # nor another group's


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_migration_learns_from_decided_rows():
    from importers.models import PendingBankRow
    from ledger.models import ImportBatch

    group = Group.objects.create(name="Home", currency="EUR")
    alice = Member.objects.create(group=group, display_name="Alice")
    Member.objects.create(group=group, display_name="Bea")
    groceries = Category.objects.get(name="Groceries")
    batch = ImportBatch.objects.create(group=group, source="revolut")

    def decided(text, ext, status="shared", deleted=False):
        expense = create_expense_from_preset(
            group,
            preset="equal",
            payer_id=alice.id,
            params={},
            description=f"desc {ext}",
            amount_cents=1000,
            currency="EUR",
            date=datetime.date(2026, 11, 2),
            category=groceries,
            source="revolut",
            external_id=ext,
        )
        if deleted:
            expense.deleted_at = timezone.now()
            expense.save()
        return PendingBankRow.objects.create(
            group=group,
            uploaded_by=alice,
            source="revolut",
            import_batch=batch,
            date=datetime.date(2026, 11, 2),
            amount_cents=1000,
            currency="EUR",
            description=text,
            external_id=ext,
            raw={},
            status=status if not deleted else "pending",
            expense=expense,
            split_preset="equal",
        )

    first = decided("ESSELUNGA SPA 4417 MILANO", "r1")
    second = decided("Esselunga S.p.A. 0921", "r2")
    undone = decided("ESSELUNGA MILANO", "r3", deleted=True)

    executor = MigrationExecutor(connection)
    executor.migrate([("importers", "0003_bankrow_merchant_memory")])
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    memory = MerchantMemory.objects.get(group=group)
    assert (memory.merchant_key, memory.description, memory.times_used) == (
        "esselunga",
        "desc r2",
        2,
    )
    linked = dict(PendingBankRow.objects.values_list("pk", "merchant_memory_id"))
    assert linked == {first.pk: memory.pk, second.pk: memory.pk, undone.pk: None}


# ---- 032: the stored key on Expense ----


def test_expense_stores_its_merchant_key(db, monkeypatch):
    """Every writer of a description stores `merchant_key(description)`: manual create, bank
    resolve, Splitwise import, update, revive and the recurring job."""
    from ledger.models import Expense
    from ledger.services.expenses import (
        delete_expense,
        revive_expense_from_preset,
        update_expense,
    )
    from ledger.services.recurring import create_rule, generate_due
    from tests.search_world import SearchWorld

    sw = SearchWorld(monkeypatch)
    for e in (sw.manual, sw.bank_2025, sw.splitwise, sw.wise):
        e.refresh_from_db()
        assert e.merchant_key == merchant_key(e.description) != ""

    e = sw.manual
    update_expense(
        e,
        description="SUMUP *BAR ROSSI",
        amount_cents=e.amount_cents,
        currency="EUR",
        date=e.date,
        category=e.category,
        payers={sw.ann.id: e.amount_cents},
        splits={sw.ann.id: e.amount_cents},
        split_type="personal",
        notes="",
        per_day=None,
        original_amount_cents=None,
        original_currency=None,
        rate_used=None,
    )
    e.refresh_from_db()
    assert e.merchant_key == "bar rossi"

    delete_expense(sw.bank_2025)
    revived = revive_expense_from_preset(
        Expense.all_objects.get(pk=sw.bank_2025.pk),
        preset="personal",
        payer_id=sw.ann.id,
        description="Conad Superstore 2026-11-02",
        date=sw.bank_2025.date,
        category=sw.groceries,
        amount_cents=sw.bank_2025.amount_cents,
    )
    assert revived.merchant_key == "conad superstore"

    create_rule(
        sw.home,
        description="Netflix 4417",
        amount_cents=1799,
        payer=sw.ann,
        split_type="personal",
        category=sw.groceries,
        frequency="monthly",
        day_of_month=1,
        start_date=datetime.date(2025, 1, 1),
    )
    generate_due(datetime.date(2025, 1, 1))
    assert Expense.objects.get(source="recurring").merchant_key == "netflix"


def test_backfill_keys_existing_expenses(db, monkeypatch):
    import importlib

    from django.apps import apps

    from ledger.models import Expense
    from tests.search_world import SearchWorld

    SearchWorld(monkeypatch)
    expected = {e.pk: merchant_key(e.description) for e in Expense.all_objects.all()}
    Expense.all_objects.update(merchant_key="")  # a row written before 032
    migration = importlib.import_module("ledger.migrations.0012_expense_search")
    migration.backfill_merchant_keys(apps, None)
    assert dict(Expense.all_objects.values_list("pk", "merchant_key")) == expected
    assert "" not in expected.values()
