"""Ticket 064 §4: skip bank lines by a column's value; a value never seen is kept and marked."""

import pytest

from importers.banks import formats, mapped, sniff
from ledger.errors import LedgerError
from tests.bank_formats_kit import WISE_SPLIT, make_format, read
from tests.test_importers_bank_split_payments import FIXTURE as SPLIT_FIXTURE
from tests.test_importers_bank_split_payments import held_rates  # noqa: F401
from tests.test_importers_bank_split_payments import stage as stage_split
from tests.tipo_kit import MAPPING, SAMPLE, csv, line, make, rows_of, stage

pytestmark = pytest.mark.django_db

EXCHANGE = [{"column": "Tipo", "values": ["Cambio valuta"]}]


def refused(code, call, *args, **kwargs):
    with pytest.raises(LedgerError) as exc:
        call(*args, **kwargs)
    assert exc.value.code == code, exc.value


def test_listed_values_are_skipped_and_an_unknown_value_reaches_review(world):
    """KEY 2. Red when an unknown value is skipped, and when the rule is ignored."""
    fmt = make(world.a, skip_rules=EXCHANGE)
    result = stage(
        world,
        line("Bar Roma", "-3.50"),
        line("EUR USD", "-50.00", "Cambio valuta"),
        line("EUR GBP", "-70.00", "CAMBIO  VALUTA"),
        line("Sportello", "-100.00", "Prelievo"),
        fmt=fmt,
    )
    assert result.skipped == {"column:Tipo: CAMBIO VALUTA": 1, "column:Tipo: Cambio valuta": 1}
    assert result.batch.bank_upload.skipped == result.skipped
    rows = rows_of(result)
    assert {d: r.status for d, r in rows.items()} == {
        "Bar Roma": "pending",
        "Sportello": "pending",
    }
    assert rows["Sportello"].new_values == [{"column": "Tipo", "value": "Prelievo"}]
    assert rows["Bar Roma"].new_values == []
    assert result.created == 2


def test_the_new_value_reaches_the_review_list(world, api_a):
    fmt = make(world.a, skip_rules=EXCHANGE)
    stage(world, line("Sportello", tipo="Prelievo"), fmt=fmt)
    (row,) = api_a.get(f"/api/groups/{world.home.id}/bank-rows/").json()["rows"]
    assert row["new_values"] == [{"column": "Tipo", "value": "Prelievo"}]


def test_two_rules_both_apply(world):
    fmt = make(world.a, skip_rules=[*EXCHANGE, {"column": "Canale", "values": ["Web"]}])
    result = stage(
        world,
        line("One", canale="Web"),
        line("Two", tipo="Cambio valuta"),
        line("Three"),
        fmt=fmt,
    )
    assert result.skipped == {"column:Canale: Web": 1, "column:Tipo: Cambio valuta": 1}
    assert set(rows_of(result)) == {"Three"}


def test_skip_column_may_also_be_a_hint(world):
    fmt = make(world.a, hint_columns=["Tipo"], skip_rules=EXCHANGE)
    rows = rows_of(stage(world, line("Bar"), line("X", tipo="Cambio valuta"), fmt=fmt))
    assert rows["Bar"].hints == [{"column": "Tipo", "value": "Pagamento"}]
    assert "X" not in rows


def test_blank_value_is_kept_without_a_mark(world):
    fmt = make(world.a, skip_rules=EXCHANGE)
    assert rows_of(stage(world, line("Bar", tipo=""), fmt=fmt))["Bar"].new_values == []


def test_skipped_line_with_a_bad_amount_is_not_an_error(world):
    fmt = make(world.a, skip_rules=EXCHANGE)
    bad = line("X", amount="n/a", tipo="Cambio valuta")
    assert stage(world, bad, line("Bar"), fmt=fmt).created == 1
    with pytest.raises(LedgerError):  # the same cell on a line that is not skipped
        stage(world, line("Y", amount="n/a"), fmt=fmt)


def _ids(rules: list, *lines: str) -> list[str]:
    mapping = formats.clean_mapping({**MAPPING, "skip_rules": rules})
    file = formats.read_with(csv(*lines), mapping, None)
    spec = formats.spec_for(formats.with_known(mapping, None, file.lines), file.columns, "EUR", 7)
    return [r.external_id for r in mapped.parse(file.lines, spec).rows]


def test_row_ids_are_unchanged_by_a_skip_rule():
    lines = (line("Bar"), line("Fx", tipo="Cambio valuta"), line("Bar"))
    without = _ids([], *lines)
    assert len(without) == 3
    assert _ids(EXCHANGE, *lines) == [without[0], without[2]]


def test_remap_keeps_earlier_known_values(world):
    fmt = make(world.a, skip_rules=EXCHANGE)
    sample = csv(line(tipo="Prelievo"))
    fmt = formats.remap_format(fmt, sample, {**MAPPING, "skip_rules": EXCHANGE})
    known = set(fmt.mapping["skip_rules"][0]["known"])
    assert known == {"Pagamento", "Cambio valuta", "Prelievo"}


def test_new_skip_column_needs_a_sample(world):
    fmt = make(world.a, skip_rules=EXCHANGE)
    rules = [{"column": "Canale", "values": ["Web"]}]
    raw = {**MAPPING, "skip_rules": rules}
    refused("skip_column_needs_sample", formats.update_format, fmt, None, raw)


def test_values_change_without_one(world):
    fmt = make(world.a, skip_rules=EXCHANGE)
    rules = [{"column": "Tipo", "values": ["Pagamento"]}]
    fmt = formats.update_format(fmt, None, {**MAPPING, "skip_rules": rules})
    rule = fmt.mapping["skip_rules"][0]
    assert rule["values"] == ["Pagamento"]
    assert set(rule["known"]) == {"Pagamento", "Cambio valuta"}


def _many(n: int) -> bytes:
    return csv(*(line(f"Shop {i}", tipo=f"Kind {i}") for i in range(n)))


def test_column_with_31_values_is_refused(world):
    rules = [{"column": "Tipo", "values": ["Kind 1"]}]
    refused("skip_column_too_many_values", make, world.a, _many(31), skip_rules=rules)


def test_column_with_30_is_accepted(world):
    fmt = make(world.a, _many(30), skip_rules=[{"column": "Tipo", "values": ["Kind 1"]}])
    assert len(fmt.mapping["skip_rules"][0]["known"]) == 30


def test_sniff_counts_the_different_values_of_each_column():
    found = sniff.sniff(_many(31))
    assert (found.distinct["tipo"], found.distinct["canale"]) == (31, 1)
    assert len(found.values["tipo"]) == 30


def test_mapping_without_rules_is_stored_as_before():
    assert "skip_rules" not in formats.clean_mapping(MAPPING)
    assert formats.clean_mapping({**MAPPING, "skip_rules": []}) == formats.clean_mapping(MAPPING)


@pytest.mark.parametrize(
    ("rules", "code"),
    [
        ([{"column": "Tipo", "values": []}], "mapping_invalid"),
        ([*EXCHANGE, {"column": "tipo ", "values": ["Pagamento"]}], "mapping_invalid"),
        ([{"column": "Nope", "values": ["x"]}], "mapping_column_missing"),
        ([{"column": "Tipo", "values": ["x"], "keep": True}], "mapping_invalid"),
    ],
)
def test_a_bad_rule_is_refused_and_a_good_one_saved(world, rules, code):
    refused(code, make, world.a, skip_rules=rules)
    assert make(world.a, skip_rules=EXCHANGE).mapping["skip_rules"][0]["column"] == "tipo"


def test_the_format_api_returns_the_columns_as_written(world, api_a):
    make(world.a, skip_rules=EXCHANGE)
    (fmt,) = api_a.get("/api/bank-formats/").json()
    assert fmt["mapping"]["skip_rules"] == [
        {"column": "Tipo", "values": ["Cambio valuta"], "known": ["Pagamento", "Cambio valuta"]}
    ]


def test_preview_counts_the_skipped_lines():
    result = formats.preview_file(SAMPLE, {**MAPPING, "skip_rules": EXCHANGE})
    assert result.skipped() == {"column:Tipo: Cambio valuta": 1}
    assert result.counts()["out"] == 1


# ---- with 061's payments paid from several balances ----

REF = "3781165441"


def _split_format(world, *skip: str):
    rules = [{"column": "Source currency", "values": list(skip)}] if skip else []
    return make_format(world.a, "wise_split", skip_rules=rules)


def _payment_rows(batch) -> list[tuple]:
    rows = batch.bank_rows.filter(payment_key__endswith=REF)
    return sorted((r.currency, r.payment_part, r.payment_parts) for r in rows)


def test_column_skipped_line_is_not_a_payment_part(world):
    fmt = _split_format(world, "VND")
    batch = stage_split(world, world.member(world.a, world.home), fmt).batch
    assert _payment_rows(batch) == [("EUR", None, None)]


def test_two_kept_lines_still_form_a_payment(world):
    batch = stage_split(world, world.member(world.a, world.home), _split_format(world)).batch
    assert _payment_rows(batch) == [("EUR", 2, 2), ("VND", 1, 2)]


def test_a_rule_added_later_leaves_the_staged_payment_complete(
    world,
    api_a,
    held_rates,  # noqa: F811
):
    fmt = _split_format(world)
    me = world.member(world.a, world.home)
    first = stage_split(world, me, fmt).batch
    rules = [{"column": "Source currency", "values": ["VND"]}]
    fmt = formats.remap_format(fmt, read(SPLIT_FIXTURE), {**WISE_SPLIT, "skip_rules": rules})
    again = stage_split(world, me, fmt, read(SPLIT_FIXTURE) + b"\n")  # other bytes, same lines
    assert again.created == 0
    lead = first.bank_rows.get(payment_key__endswith=REF, payment_part=1)
    url = f"/api/groups/{world.home.id}/bank-rows/{lead.id}/resolve"
    res = api_a.post(url, {"decision": "personal"}, format="json")
    assert res.status_code == 200, res.content
