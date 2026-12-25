"""A person's bank formats (042, per profile since 060): validate a mapping, preview it, save it,
and read an upload with the format the person picked.

There are no built-in formats (ADR 019). Row ids: docs/adr/010.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Any

from django.db import transaction
from django.utils import timezone

from importers import limits
from importers.banks import mapped, xlsx
from importers.banks.common import (
    DATE_FORMATS,
    DECIMALS,
    DELIMITERS,
    THOUSANDS,
    AmountSpec,
    CsvLine,
    RawRow,
    collapse_spaces,
    decode_as,
    decode_chain,
    fingerprint,
    header_columns,
    keyed_lines,
    normalise_header,
    split_rows,
)
from importers.banks.sniff import (
    MAX_CHIP_VALUES,
    SCAN_LINES,
    decode,
    find_header,
    guess_delimiter,
    header_index_for,
)
from importers.models import BankFormat
from ledger.errors import LedgerError

MAX_NAME = 60
PREVIEW_FIRST = 10
PREVIEW_MAX_LINES = 50
MAX_VALUES = 50
MAX_VALUE_LENGTH = 100
MAX_HINTS = 10
MAX_SKIP_RULES = 10
# A skip column holds a small set of kinds (Revolut "Tipo"), all shown as chips: same cap as sniff.
MAX_SKIP_VALUES = MAX_CHIP_VALUES
FILE_TYPES = ("csv", "xlsx")
MAPPING_KEYS = {
    "file_type",
    "sheet",
    "encoding",
    "delimiter",
    "date_column",
    "date_format",
    "amount",
    "decimal",
    "thousands",
    "description_columns",
    "merchant_column",
    "reference_column",
    "currency_column",
    "hint_columns",
    "fee_column",
    "status",
    "money_in",
    "shop_amount_column",
    "shop_currency_column",
    "merge_parts",
    "skip_rules",
}
OPTIONAL_COLUMNS = (
    "merchant_column",
    "reference_column",
    "currency_column",
    "fee_column",
)
# 061: what the shop got, used only to merge a payment paid from several balances. Stored only
# when mapped, and `merge_parts` only when off, so mappings saved before 061 stay canonical.
SHOP_COLUMNS = ("shop_amount_column", "shop_currency_column")


def _invalid(message: str) -> LedgerError:
    return LedgerError("mapping_invalid", message)


def _column(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{field} must name a column")
    return normalise_header(value)


def _values(raw: Any, field: str, *, allow_empty: bool = True) -> list[str]:
    """A list of cell values as written (stripped), unique once folded."""
    if not isinstance(raw, list) or len(raw) > MAX_VALUES:
        raise _invalid(f"{field} must list at most {MAX_VALUES} values")
    out: list[str] = []
    seen: set[str] = set()
    for v in raw:
        if not isinstance(v, str) or not v.strip() or len(v) > MAX_VALUE_LENGTH:
            raise _invalid(f"{field} values must be 1 to {MAX_VALUE_LENGTH} characters")
        folded = mapped.fold_value(v)
        if folded not in seen:
            seen.add(folded)
            out.append(v.strip())
    if not out and not allow_empty:
        raise _invalid(f"{field} needs at least one value")
    return out


def _clean_amount(amount: Any) -> dict:
    if not isinstance(amount, dict):
        raise _invalid("amount must be an object")
    mode = amount.get("mode")
    if mode == "signed" and set(amount) <= {"mode", "column", "money_out"}:
        if amount.get("money_out") not in ("negative", "positive"):
            raise _invalid("amount.money_out must be negative or positive")
        return {
            "mode": "signed",
            "column": _column(amount.get("column"), "amount.column"),
            "money_out": amount["money_out"],
        }
    if mode == "direction" and set(amount) <= {
        "mode",
        "column",
        "direction_column",
        "out",
        "in",
        "skip",
    }:
        lists = {
            "out": _values(amount.get("out", []), "amount.out", allow_empty=False),
            "in": _values(amount.get("in", []), "amount.in"),
            "skip": _values(amount.get("skip", []), "amount.skip"),
        }
        folded = [mapped.fold_value(v) for values in lists.values() for v in values]
        repeated = [v for v, n in Counter(folded).items() if n > 1]
        if repeated:
            raise _invalid(f"the direction value {repeated[0]!r} is in more than one list")
        return {
            "mode": "direction",
            "column": _column(amount.get("column"), "amount.column"),
            "direction_column": _column(amount.get("direction_column"), "amount.direction_column"),
            **lists,
        }
    if mode == "debit_credit" and set(amount) <= {"mode", "debit", "credit"}:
        return {
            "mode": "debit_credit",
            "debit": _column(amount.get("debit"), "amount.debit"),
            "credit": _column(amount.get("credit"), "amount.credit"),
        }
    raise _invalid(
        "amount.mode must be signed (column, money_out), direction (column, direction_column, "
        "out, in, skip) or debit_credit (debit, credit)"
    )


def _clean_skip_rules(raw: Any) -> list[dict]:
    """[{column, values}]; `known` is the server's own (`with_known`), so a sent one is dropped."""
    if not isinstance(raw, list) or len(raw) > MAX_SKIP_RULES:
        raise _invalid(f"skip_rules must list at most {MAX_SKIP_RULES} rules")
    out: list[dict] = []
    for rule in raw:
        if not isinstance(rule, dict) or not set(rule) <= {"column", "values", "known"}:
            raise _invalid("a skip rule is {column, values}")
        column = _column(rule.get("column"), "skip_rules.column")
        if any(r["column"] == column for r in out):
            raise _invalid(f"column {column!r} has two skip rules")
        values = _values(rule.get("values", []), "skip_rules.values", allow_empty=False)
        out.append({"column": column, "values": values})
    return out


def with_known(mapping: dict, stored: dict | None, lines: list[CsvLine] | None) -> dict:
    """Give every skip rule the values its column is known to hold (064): what the format knew
    before, plus the sample's. A value outside them is "new" at import. Without a sample the
    stored ones stay, and a new column has nothing to compare with."""
    if not mapping.get("skip_rules"):
        return mapping
    before = {r["column"]: r["known"] for r in (stored or {}).get("skip_rules") or []}
    rules = []
    for rule in mapping["skip_rules"]:
        column = rule["column"]
        known = {mapped.fold_value(v): v for v in before.get(column, [])}
        if lines is not None:
            sample: dict[str, str] = {}
            for line in lines:
                text = collapse_spaces(line.values.get(column, ""))
                if text:
                    sample.setdefault(mapped.fold_value(text), text)
            if len(sample) > MAX_SKIP_VALUES:
                raise LedgerError(
                    "skip_column_too_many_values",
                    f"column {column!r} has {len(sample)} different values; rows can be skipped "
                    f"by a column with at most {MAX_SKIP_VALUES}",
                )
            known = {**known, **sample}
        elif column not in before:
            raise LedgerError(
                "skip_column_needs_sample", f"upload a sample file to skip by column {column!r}"
            )
        rules.append({**rule, "known": list(known.values())})
    return {**mapping, "skip_rules": rules}


def clean_mapping(raw: Any) -> dict:
    """The mapping as stored: strict shape, column names normalised. No file needed."""
    if not isinstance(raw, dict):
        raise _invalid("mapping must be an object")
    unknown = set(raw) - MAPPING_KEYS
    if unknown:
        raise _invalid(f"unknown mapping keys: {', '.join(sorted(unknown))}")
    file_type = raw.get("file_type", "csv")
    if file_type not in FILE_TYPES:
        raise _invalid("file_type must be csv or xlsx")
    out: dict[str, Any] = {"file_type": file_type}
    if file_type == "xlsx":
        sheet = raw.get("sheet")
        if not isinstance(sheet, str) or not sheet.strip():
            raise _invalid("an xlsx format names its sheet")
        out["sheet"], out["encoding"], out["delimiter"] = sheet, None, None
    else:
        encoding = raw.get("encoding")
        if encoding is not None and encoding not in ("utf-8", "cp1252", "latin-1"):
            raise _invalid("encoding must be null (automatic), utf-8, cp1252 or latin-1")
        if raw.get("delimiter") not in DELIMITERS:
            raise _invalid("delimiter must be one of , ; tab |")
        out["sheet"], out["encoding"], out["delimiter"] = None, encoding, raw["delimiter"]
    out["date_column"] = _column(raw.get("date_column"), "date_column")
    if raw.get("date_format") not in DATE_FORMATS:
        raise _invalid(f"date_format must be one of {', '.join(DATE_FORMATS)}")
    out["date_format"] = raw["date_format"]
    out["amount"] = _clean_amount(raw.get("amount"))
    decimal, thousands = raw.get("decimal"), raw.get("thousands")
    if decimal not in DECIMALS or thousands not in THOUSANDS:
        raise _invalid("decimal must be . or , and thousands one of null . , space '")
    try:
        AmountSpec(decimal, thousands)
    except ValueError as exc:
        raise _invalid(str(exc)) from exc
    out["decimal"], out["thousands"] = decimal, thousands
    descriptions = raw.get("description_columns")
    if not isinstance(descriptions, list) or not 1 <= len(descriptions) <= 3:
        raise _invalid("description_columns must list one to three columns")
    out["description_columns"] = [_column(c, "description_columns") for c in descriptions]
    for key in OPTIONAL_COLUMNS:
        value = raw.get(key)
        out[key] = None if value is None else _column(value, key)
    hints = raw.get("hint_columns", [])
    if not isinstance(hints, list) or len(hints) > MAX_HINTS:
        raise _invalid(f"hint_columns must list at most {MAX_HINTS} columns")
    out["hint_columns"] = [_column(c, "hint_columns") for c in hints]
    status = raw.get("status")
    if status is None:
        out["status"] = None
    elif isinstance(status, dict) and set(status) <= {"column", "keep"}:
        out["status"] = {
            "column": _column(status.get("column"), "status.column"),
            "keep": _values(status.get("keep", []), "status.keep", allow_empty=False),
        }
    else:
        raise _invalid("status must be null or {column, keep}")
    money_in = raw.get("money_in", False)
    if not isinstance(money_in, bool):
        raise _invalid("money_in must be true or false")
    out["money_in"] = money_in
    # 061: lines sharing a Bank row id are staged as one payment (merged in review) by default.
    merge_parts = raw.get("merge_parts", True)
    if not isinstance(merge_parts, bool):
        raise _invalid("merge_parts must be true or false")
    if not merge_parts:
        out["merge_parts"] = False
    for key in SHOP_COLUMNS:
        if raw.get(key) is not None:
            out[key] = _column(raw[key], key)
    skip_rules = _clean_skip_rules(raw.get("skip_rules") or [])
    if skip_rules:
        out["skip_rules"] = skip_rules
    # One column, one role (060 §7): every role, hints included. Skip rules are not a role.
    repeated = [c for c, n in Counter(mapped_columns(out)).items() if n > 1]
    if repeated:
        raise _invalid(f"column {repeated[0]!r} is mapped to more than one field")
    return out


def mapped_columns(mapping: dict) -> list[str]:
    amount = mapping["amount"]
    cols = [mapping["date_column"]]
    if amount["mode"] == "signed":
        cols.append(amount["column"])
    elif amount["mode"] == "direction":
        cols += [amount["column"], amount["direction_column"]]
    else:
        cols += [amount["debit"], amount["credit"]]
    cols += list(mapping["description_columns"])
    cols += [mapping[k] for k in (*OPTIONAL_COLUMNS, *SHOP_COLUMNS) if mapping.get(k) is not None]
    cols += list(mapping.get("hint_columns") or [])
    if mapping.get("status"):
        cols.append(mapping["status"]["column"])
    return cols


def _folded(values: list[str]) -> frozenset[str]:
    return frozenset(mapped.fold_value(v) for v in values)


def spec_for(
    mapping: dict, columns: list[str], currency: str | None, format_id: int
) -> mapped.MappedSpec:
    present = {normalise_header(c) for c in columns}
    shown = {normalise_header(c): c for c in columns}
    skip_rules = mapping.get("skip_rules") or []
    wanted = dict.fromkeys(mapped_columns(mapping) + [r["column"] for r in skip_rules])
    missing = [c for c in wanted if c not in present]
    if missing:
        raise LedgerError(
            "mapping_column_missing",
            "the file has no column " + ", ".join(repr(shown.get(c, c)) for c in missing),
        )
    amount = mapping["amount"]
    mode = amount["mode"]
    status = mapping.get("status")
    hints = tuple(mapping.get("hint_columns") or [])
    return mapped.MappedSpec(
        format_id=format_id,
        date_column=mapping["date_column"],
        date_format=mapping["date_format"],
        default_currency=currency,
        description_columns=tuple(mapping["description_columns"]),
        amount=AmountSpec(mapping["decimal"], mapping["thousands"]),
        amount_column=amount["column"] if mode in ("signed", "direction") else None,
        money_out_negative=(amount["money_out"] == "negative") if mode == "signed" else True,
        direction_column=amount["direction_column"] if mode == "direction" else None,
        direction_out=_folded(amount["out"]) if mode == "direction" else frozenset(),
        direction_in=_folded(amount["in"]) if mode == "direction" else frozenset(),
        direction_skip=_folded(amount["skip"]) if mode == "direction" else frozenset(),
        debit_column=amount["debit"] if mode == "debit_credit" else None,
        credit_column=amount["credit"] if mode == "debit_credit" else None,
        merchant_column=mapping["merchant_column"],
        reference_column=mapping["reference_column"],
        currency_column=mapping["currency_column"],
        fee_column=mapping.get("fee_column"),
        status_column=status["column"] if status else None,
        status_keep=_folded(status["keep"]) if status else frozenset(),
        money_in=bool(mapping.get("money_in")),
        hint_columns=hints,
        hint_labels=tuple(shown.get(c, c) for c in hints),
        shop_amount_column=mapping.get("shop_amount_column"),
        shop_currency_column=mapping.get("shop_currency_column"),
        skip_rules=tuple(
            mapped.SkipRule(
                r["column"],
                shown.get(r["column"], r["column"]),
                _folded(r["values"]),
                _folded(r.get("known", [])),
            )
            for r in skip_rules
        ),
    )


@dataclass(frozen=True)
class ReadFile:
    columns: list[str]  # header as written, blanks dropped
    header_row: int
    lines: list[CsvLine]  # keyed by normalised header


def raw_rows(data: bytes, mapping: dict) -> list[RawRow]:
    """The file's rows read the way the mapping says (sheet, or encoding + delimiter)."""
    if mapping["file_type"] == "xlsx":
        if not xlsx.is_xlsx(data):
            raise LedgerError("file_type_mismatch", "this format reads XLSX files; this is not one")
        return xlsx.read_rows(data, mapping["sheet"])
    if xlsx.is_xlsx(data):
        raise LedgerError("file_type_mismatch", "this format reads CSV files; this is an XLSX file")
    text, _ = decode(data, mapping["encoding"])
    return split_rows(text, mapping["delimiter"])


def read_with(data: bytes, mapping: dict, header_row: int | None) -> ReadFile:
    """Read a sample with the mapping; header found or given."""
    rows = raw_rows(data, mapping)
    index = header_index_for(rows, header_row)
    if index is None:
        raise LedgerError(
            "header_row_invalid", "no line looks like the column names; choose the header line"
        )
    return ReadFile(header_columns(rows[index].cells), rows[index].number, keyed_lines(rows, index))


@dataclass(frozen=True)
class PreviewResult:
    file: ReadFile
    preview: mapped.MappedPreview

    @property
    def clean(self) -> bool:
        return self.preview.clean

    def shown(self) -> list[mapped.LineResult]:
        """The first 10 data lines, plus every error line, at most 50 in file order."""
        lines = [r for r in self.preview.lines if r.kind != "ignored"]
        keep = {id(r) for r in lines[:PREVIEW_FIRST]}
        keep |= {id(r) for r in lines if r.kind in ("error", "identical")}
        return [r for r in lines if id(r) in keep][:PREVIEW_MAX_LINES]

    def counts(self) -> dict[str, int]:
        kinds = Counter(r.kind for r in self.preview.lines)
        return {
            "out": kinds["out"],
            "in": kinds["in"],
            "skipped": kinds["skipped"],
            "ignored": kinds["ignored"],
            "errors": kinds["error"],
            "identical": kinds["identical"],
            "payment_groups": len(
                {
                    r.row.payment_key
                    for r in self.preview.lines
                    if r.row is not None and r.row.payment_part is not None
                }
            ),
        }

    def skipped(self) -> dict[str, int]:
        reasons = Counter(
            r.skip_reason for r in self.preview.lines if r.kind in ("skipped", "identical")
        )
        return dict(sorted(reasons.items()))

    def cents_by_currency(self) -> dict[str, int]:
        cents: Counter[str] = Counter()
        for r in self.preview.lines:
            if r.row is not None and r.row.direction == "out":
                cents[r.row.currency] += r.row.amount_cents
        return dict(sorted(cents.items()))

    def summary(self) -> str:
        problems = [
            f"line {p.line}: {p.column} {p.value!r} ({p.code})"
            for r in self.preview.lines
            for p in r.problems
        ]
        problems += [message for _, message in self.preview.file_errors]
        more = f" and {len(problems) - 5} more" if len(problems) > 5 else ""
        return "; ".join(problems[:5]) + more


def preview_file(
    data: bytes,
    raw_mapping: Any,
    header_row: int | None = None,
    format_id: int = 0,
    currency: str | None = None,
) -> PreviewResult:
    mapping = clean_mapping(raw_mapping)
    file = read_with(data, mapping, header_row)
    mapping = with_known(mapping, None, file.lines)
    spec = spec_for(mapping, file.columns, currency, format_id)
    return PreviewResult(file, mapped.preview(file.lines, spec))


def _clean_name(name: Any) -> str:
    text = name.strip() if isinstance(name, str) else ""
    if not 1 <= len(text) <= MAX_NAME:
        raise LedgerError("invalid_name", f"name the bank in 1 to {MAX_NAME} characters")
    return text


def _checked(
    data: bytes,
    raw_mapping: Any,
    header_row: int | None,
    format_id: int,
    stored: dict | None = None,
) -> tuple[dict, ReadFile]:
    mapping = clean_mapping(raw_mapping)
    file = read_with(data, mapping, header_row)
    mapping = with_known(mapping, stored, file.lines)
    spec = spec_for(mapping, file.columns, None, format_id)
    result = PreviewResult(file, mapped.preview(file.lines, spec))
    if not result.clean:
        # The server's own guard: the Save button is only a convenience (042 KEY test).
        raise LedgerError("mapping_preview_errors", result.summary())
    return mapping, file


def create_format(
    owner,
    name: Any,
    data: bytes,
    raw_mapping: Any,
    header_row: int | None = None,
) -> BankFormat:
    """Save a format from a sample. Never stages anything (060)."""
    clean = _clean_name(name)
    mapping, file = _checked(data, raw_mapping, header_row, 0)
    return BankFormat.objects.create(
        owner=owner,
        name=clean,
        file_type=mapping["file_type"],
        columns=file.columns,
        header_fingerprint=fingerprint(file.columns),
        mapping=mapping,
    )


def remap_format(
    fmt: BankFormat,
    data: bytes,
    raw_mapping: Any,
    name: Any = None,
    header_row: int | None = None,
) -> BankFormat:
    """Replace a format's columns and mapping from a new sample, keeping its pk (so unchanged
    rows keep their ids)."""
    clean = _clean_name(name) if name is not None else fmt.name
    with transaction.atomic():
        locked = BankFormat.objects.select_for_update().get(pk=fmt.pk)
        mapping, file = _checked(data, raw_mapping, header_row, fmt.pk, locked.mapping)
        locked.name = clean
        locked.file_type = mapping["file_type"]
        locked.columns = file.columns
        locked.header_fingerprint = fingerprint(file.columns)
        locked.mapping = mapping
        locked.save()
    return locked


def update_format(fmt: BankFormat, name: Any = None, raw_mapping: Any = None) -> BankFormat:
    """Rename, or change settings against the stored columns (no file, so no preview)."""
    with transaction.atomic():
        locked = BankFormat.objects.select_for_update().get(pk=fmt.pk)
        fields = ["updated_at"]
        if name is not None:
            locked.name = _clean_name(name)
            fields.append("name")
        if raw_mapping is not None:
            mapping = clean_mapping(raw_mapping)
            if mapping["file_type"] != locked.file_type:
                raise _invalid("the file type changes only with a new sample file")
            spec_for(mapping, locked.columns, None, locked.pk)  # every mapped column exists
            mapping = with_known(mapping, locked.mapping, None)
            locked.mapping = mapping
            fields.append("mapping")
        locked.save(update_fields=fields)
    return locked


def delete_format(fmt: BankFormat) -> None:
    # Soft delete only: the pk lives on in row ids (ADR 010) and must never be reused.
    BankFormat.objects.filter(pk=fmt.pk).update(deleted_at=timezone.now())


def format_ref(fmt: BankFormat) -> dict:
    return {"id": fmt.pk, "name": fmt.name}


def _diff(stored: list[str], found: list[str]) -> tuple[list[str], list[str]]:
    stored_keys = {normalise_header(c) for c in stored}
    found_keys = {normalise_header(c) for c in found}
    missing = [c for c in stored if normalise_header(c) not in found_keys]
    added = [c for c in found if normalise_header(c) not in stored_keys]
    return missing, added


def _mismatch(fmt: BankFormat, missing: list[str], added: list[str], sheet_missing: bool):
    if sheet_missing:
        reason = f"it has no sheet {fmt.mapping['sheet']!r}"
    else:
        parts = []
        if missing:
            parts.append("missing " + ", ".join(f"‘{c}’" for c in missing))
        if added:
            parts.append("new " + ", ".join(f"‘{c}’" for c in added))
        reason = "; ".join(parts) or "its column names were not found"
    return LedgerError(
        "bank_format_mismatch",
        f"This file doesn't match ‘{fmt.name}’: {reason}",
        data={
            "format": format_ref(fmt),
            "missing": missing,
            "added": added,
            "sheet_missing": sheet_missing,
        },
    )


def _found_columns(data: bytes, rows: list[RawRow] | None) -> list[str]:
    """The most header-like row of a file that did not match, for the missing/new lists."""
    if rows is None:
        text, _ = decode_chain(data)
        rows = split_rows(text, guess_delimiter(text))
    index = find_header(rows)
    if index is None:
        return []
    try:
        return header_columns(rows[index].cells)
    except LedgerError:
        return []


def read_for_import(fmt: BankFormat, data: bytes) -> ReadFile:
    """Find the format's header line (by its column set, first 50 lines) or refuse with the
    missing and new columns. Any difference stops the import (ticket 060 §10)."""
    mapping = fmt.mapping
    rows: list[RawRow] | None
    if mapping["file_type"] == "xlsx":
        if not xlsx.is_xlsx(data):
            raise _mismatch(fmt, list(fmt.columns), [], False)
        try:
            rows = xlsx.read_rows(data, mapping["sheet"])
        except LedgerError as exc:
            if exc.code == "sheet_missing":
                raise _mismatch(fmt, [], [], True) from exc
            raise
    else:
        if xlsx.is_xlsx(data):
            raise _mismatch(fmt, list(fmt.columns), [], False)
        encoding = mapping.get("encoding")
        text = decode_as(data, encoding) if encoding else decode_chain(data)[0]
        try:
            rows = split_rows(text, mapping["delimiter"]) if text is not None else None
        except LedgerError as exc:
            if exc.code == limits.CODE:
                raise
            rows = None
    for i, row in enumerate((rows or [])[:SCAN_LINES]):
        try:
            columns = header_columns(row.cells)
        except LedgerError:
            continue
        if columns and fingerprint(columns) == fmt.header_fingerprint:
            return ReadFile(columns, row.number, keyed_lines(rows or [], i))
    found = _found_columns(data, rows if mapping["file_type"] == "xlsx" else None)
    if not found and rows:
        found = _found_columns(data, rows)
    missing, added = _diff(list(fmt.columns), found)
    raise _mismatch(fmt, missing, added, False)


def parse_for_import(fmt: BankFormat, data: bytes, currency: str) -> mapped.MappedParse:
    """Read and parse an upload with the picked format; a refusal names the format so the
    page can offer "Edit format with this file"."""
    file = read_for_import(fmt, data)
    try:
        spec = spec_for(fmt.mapping, file.columns, currency, fmt.pk)
        return mapped.parse(file.lines, spec)
    except LedgerError as exc:
        raise LedgerError(exc.code, exc.message, data={"format": format_ref(fmt)}) from exc


def touch(fmt: BankFormat) -> None:
    BankFormat.objects.filter(pk=fmt.pk).update(last_used_at=timezone.now())


def display_column(name: str | None, columns: list[str]) -> str | None:
    """A normalised column name → its spelling in the file (`a/b` pairs part by part)."""
    if name is None:
        return None
    shown = {normalise_header(c): c for c in columns}
    return "/".join(shown.get(part, part) for part in name.split("/"))


def display_mapping(mapping: dict, columns: list[str]) -> dict:
    """The stored mapping with every column in the file's own spelling, for the editor."""
    out = dict(mapping)
    out["date_column"] = display_column(mapping["date_column"], columns)
    amount = dict(mapping["amount"])
    for key in ("column", "debit", "credit", "direction_column"):
        if key in amount:
            amount[key] = display_column(amount[key], columns)
    out["amount"] = amount
    out["description_columns"] = [
        display_column(c, columns) for c in mapping["description_columns"]
    ]
    for key in OPTIONAL_COLUMNS:
        out[key] = display_column(mapping.get(key), columns)
    for key in SHOP_COLUMNS:
        if mapping.get(key) is not None:
            out[key] = display_column(mapping[key], columns)
    out["hint_columns"] = [display_column(c, columns) for c in mapping.get("hint_columns") or []]
    if mapping.get("status"):
        out["status"] = {
            "column": display_column(mapping["status"]["column"], columns),
            "keep": list(mapping["status"]["keep"]),
        }
    if mapping.get("skip_rules"):
        out["skip_rules"] = [
            {**r, "column": display_column(r["column"], columns)} for r in mapping["skip_rules"]
        ]
    return out
