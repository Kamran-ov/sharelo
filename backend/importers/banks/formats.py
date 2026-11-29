"""User-mapped bank formats (042): validate a mapping, preview it, save it, recognise it later.

Decisions in docs/adr/011-bank-format-recognition.md; row ids in docs/adr/010.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Any

from django.db import transaction
from django.utils import timezone

from importers.banks import mapped
from importers.banks.common import (
    DATE_FORMATS,
    DECIMALS,
    DELIMITERS,
    THOUSANDS,
    AmountSpec,
    CsvLine,
    decode_as,
    decode_chain,
    detect,
    fingerprint,
    header_columns,
    keyed_lines,
    normalise_header,
    split_rows,
)
from importers.banks.sniff import SCAN_LINES, decode, find_header, guess_delimiter, header_index_for
from importers.models import BankFormat
from ledger.errors import LedgerError
from ledger.models import Group, Member

MAX_NAME = 60
PREVIEW_FIRST = 10
PREVIEW_MAX_LINES = 50
MAPPING_KEYS = {
    "date_column",
    "date_format",
    "amount",
    "decimal",
    "thousands",
    "description_columns",
    "merchant_column",
    "reference_column",
    "currency_column",
    "encoding",
    "delimiter",
}
OPTIONAL_COLUMNS = ("merchant_column", "reference_column", "currency_column")


def _invalid(message: str) -> LedgerError:
    return LedgerError("mapping_invalid", message)


def _column(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{field} must name a column")
    return normalise_header(value)


def clean_mapping(raw: Any) -> dict:
    """The mapping as stored: strict shape, column names normalised. No file needed."""
    if not isinstance(raw, dict):
        raise _invalid("mapping must be an object")
    unknown = set(raw) - MAPPING_KEYS
    if unknown:
        raise _invalid(f"unknown mapping keys: {', '.join(sorted(unknown))}")
    out: dict[str, Any] = {"date_column": _column(raw.get("date_column"), "date_column")}
    if raw.get("date_format") not in DATE_FORMATS:
        raise _invalid(f"date_format must be one of {', '.join(DATE_FORMATS)}")
    out["date_format"] = raw["date_format"]
    amount = raw.get("amount")
    if not isinstance(amount, dict):
        raise _invalid("amount must be an object")
    if amount.get("mode") == "signed" and set(amount) <= {"mode", "column", "money_out"}:
        if amount.get("money_out") not in ("negative", "positive"):
            raise _invalid("amount.money_out must be negative or positive")
        out["amount"] = {
            "mode": "signed",
            "column": _column(amount.get("column"), "amount.column"),
            "money_out": amount["money_out"],
        }
    elif amount.get("mode") == "debit_credit" and set(amount) <= {"mode", "debit", "credit"}:
        out["amount"] = {
            "mode": "debit_credit",
            "debit": _column(amount.get("debit"), "amount.debit"),
            "credit": _column(amount.get("credit"), "amount.credit"),
        }
    else:
        raise _invalid("amount.mode must be signed (column, money_out) or debit_credit")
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
    encoding = raw.get("encoding")
    if encoding is not None and encoding not in ("utf-8", "cp1252", "latin-1"):
        raise _invalid("encoding must be null (automatic), utf-8, cp1252 or latin-1")
    out["encoding"] = encoding
    if raw.get("delimiter") not in DELIMITERS:
        raise _invalid("delimiter must be one of , ; tab |")
    out["delimiter"] = raw["delimiter"]
    used = mapped_columns(out)
    repeated = [c for c, n in Counter(used).items() if n > 1]
    if repeated:
        raise _invalid(f"column {repeated[0]!r} is mapped to more than one field")
    return out


def mapped_columns(mapping: dict) -> list[str]:
    amount = mapping["amount"]
    cols = [mapping["date_column"]]
    if amount["mode"] == "signed":
        cols.append(amount["column"])
    else:
        cols += [amount["debit"], amount["credit"]]
    cols += list(mapping["description_columns"])
    cols += [mapping[k] for k in OPTIONAL_COLUMNS if mapping[k] is not None]
    return cols


def spec_for(mapping: dict, columns: list[str], group: Group, format_id: int) -> mapped.MappedSpec:
    present = {normalise_header(c) for c in columns}
    shown = {normalise_header(c): c for c in columns}
    missing = [c for c in mapped_columns(mapping) if c not in present]
    if missing:
        raise LedgerError(
            "mapping_column_missing",
            "the file has no column " + ", ".join(repr(shown.get(c, c)) for c in missing),
        )
    amount = mapping["amount"]
    signed = amount["mode"] == "signed"
    return mapped.MappedSpec(
        format_id=format_id,
        date_column=mapping["date_column"],
        date_format=mapping["date_format"],
        default_currency=group.currency,
        description_columns=tuple(mapping["description_columns"]),
        amount=AmountSpec(mapping["decimal"], mapping["thousands"]),
        amount_column=amount["column"] if signed else None,
        money_out_negative=(amount["money_out"] == "negative") if signed else True,
        debit_column=None if signed else amount["debit"],
        credit_column=None if signed else amount["credit"],
        merchant_column=mapping["merchant_column"],
        reference_column=mapping["reference_column"],
        currency_column=mapping["currency_column"],
    )


@dataclass(frozen=True)
class ReadFile:
    columns: list[str]  # header as written, blanks dropped
    header_row: int
    lines: list[CsvLine]  # keyed by normalised header


def read_with(data: bytes, mapping: dict, header_row: int | None) -> ReadFile:
    """Read a file with the mapping's encoding and delimiter; header found or given."""
    text, _ = decode(data, mapping["encoding"])
    rows = split_rows(text, mapping["delimiter"])
    index = header_index_for(rows, header_row)
    if index is None:
        raise LedgerError(
            "header_row_invalid", "no line looks like the column names; choose the header line"
        )
    return ReadFile(header_columns(rows[index].cells), rows[index].number, keyed_lines(rows, index))


def _cents_by_currency(results: list[mapped.LineResult]) -> dict[str, int]:
    cents: Counter[str] = Counter()
    for r in results:
        if r.row is not None:
            cents[r.row.currency] += r.row.amount_cents
    return dict(sorted(cents.items()))


@dataclass(frozen=True)
class PreviewResult:
    file: ReadFile
    preview: mapped.MappedPreview

    @property
    def clean(self) -> bool:
        return self.preview.clean

    def shown(self) -> list[mapped.LineResult]:
        """The first 10 data lines, plus every error line, at most 50 in file order."""
        lines = self.preview.lines
        keep = {id(r) for r in lines[:PREVIEW_FIRST]}
        keep |= {id(r) for r in lines if r.kind == "error"}
        return [r for r in lines if id(r) in keep][:PREVIEW_MAX_LINES]

    def counts(self) -> dict[str, int]:
        kinds = Counter(r.kind for r in self.preview.lines)
        return {
            "out": kinds["out"],
            "in_or_ignored": kinds["in"] + kinds["ignored"],
            "errors": kinds["error"],
        }

    def cents_by_currency(self) -> dict[str, int]:
        return _cents_by_currency(self.preview.lines)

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
    group: Group, data: bytes, raw_mapping: Any, header_row: int | None = None, format_id: int = 0
) -> PreviewResult:
    mapping = clean_mapping(raw_mapping)
    file = read_with(data, mapping, header_row)
    spec = spec_for(mapping, file.columns, group, format_id)
    return PreviewResult(file, mapped.preview(file.lines, spec))


def _clean_name(name: Any) -> str:
    text = name.strip() if isinstance(name, str) else ""
    if not 1 <= len(text) <= MAX_NAME:
        raise LedgerError("invalid_name", f"name the bank in 1 to {MAX_NAME} characters")
    return text


def _is_builtin(columns: list[str]) -> bool:
    try:
        detect(columns)
    except LedgerError:
        return False
    return True


def _checked(
    group: Group, data: bytes, raw_mapping: Any, header_row: int | None, exclude: int | None
) -> tuple[dict, ReadFile, str]:
    mapping = clean_mapping(raw_mapping)
    file = read_with(data, mapping, header_row)
    if _is_builtin(file.columns):
        raise LedgerError(
            "bank_format_builtin", "this is a Revolut or Wise file: upload it directly"
        )
    spec = spec_for(mapping, file.columns, group, exclude or 0)
    result = PreviewResult(file, mapped.preview(file.lines, spec))
    if not result.clean:
        # The server's own guard: the Save button is only a convenience (042 KEY test).
        raise LedgerError("mapping_preview_errors", result.summary())
    fp = fingerprint(file.columns)
    clash = BankFormat.objects.filter(group=group, header_fingerprint=fp)
    if exclude is not None:
        clash = clash.exclude(pk=exclude)
    if clash.exists():
        raise LedgerError(
            "bank_format_exists", f"these columns are already the format {clash.first().name!r}"
        )
    return mapping, file, fp


def create_format(
    group: Group,
    member: Member,
    name: Any,
    data: bytes,
    raw_mapping: Any,
    header_row: int | None = None,
) -> BankFormat:
    clean = _clean_name(name)
    mapping, file, fp = _checked(group, data, raw_mapping, header_row, exclude=None)
    return BankFormat.objects.create(
        group=group,
        name=clean,
        columns=file.columns,
        header_fingerprint=fp,
        mapping=mapping,
        created_by=member,
    )


def remap_format(
    fmt: BankFormat,
    data: bytes,
    raw_mapping: Any,
    name: Any = None,
    header_row: int | None = None,
) -> BankFormat:
    """Replace a format's columns and mapping, keeping its pk (so unchanged ids stay equal)."""
    clean = _clean_name(name) if name is not None else fmt.name
    with transaction.atomic():
        locked = BankFormat.objects.select_for_update().get(pk=fmt.pk)
        mapping, file, fp = _checked(locked.group, data, raw_mapping, header_row, exclude=fmt.pk)
        locked.name = clean
        locked.columns = file.columns
        locked.header_fingerprint = fp
        locked.mapping = mapping
        locked.save()
    return locked


def rename_format(fmt: BankFormat, name: Any) -> BankFormat:
    fmt.name = _clean_name(name)
    fmt.save(update_fields=["name", "updated_at"])
    return fmt


def delete_format(fmt: BankFormat) -> None:
    # Soft delete only: the pk lives on in row ids (ADR 010) and must never be reused.
    BankFormat.objects.filter(pk=fmt.pk).update(deleted_at=timezone.now())


def format_ref(fmt: BankFormat) -> dict:
    return {"id": fmt.pk, "name": fmt.name}


@dataclass(frozen=True)
class Recognised:
    format: BankFormat
    file: ReadFile


def recognise(group: Group, data: bytes) -> Recognised | None:
    """The group's live format whose header set appears in the first 50 lines, else None.

    Each format is read with its explicit encoding (strict) or the decode chain, and its own
    delimiter; the header row is found by fingerprint, so reordered columns and changed info
    lines above the header are harmless.
    """
    chain_text: str | None = None
    for fmt in BankFormat.objects.filter(group=group).order_by("id"):
        encoding = fmt.mapping.get("encoding")
        if encoding:
            text = decode_as(data, encoding)
            if text is None:
                continue
        else:
            if chain_text is None:
                chain_text, _ = decode_chain(data)
            text = chain_text
        try:
            rows = split_rows(text, fmt.mapping["delimiter"])
        except LedgerError:
            continue
        for i, row in enumerate(rows[:SCAN_LINES]):
            try:
                columns = header_columns(row.cells)
            except LedgerError:
                continue
            if columns and fingerprint(columns) == fmt.header_fingerprint:
                return Recognised(fmt, ReadFile(columns, row.number, keyed_lines(rows, i)))
    return None


def parse_recognised(group: Group, found: Recognised) -> mapped.MappedParse:
    """Parse with a recognised format; any refusal names the format so the UI offers Edit."""
    try:
        spec = spec_for(found.format.mapping, found.file.columns, group, found.format.pk)
        return mapped.parse(found.file.lines, spec)
    except LedgerError as exc:
        raise LedgerError(exc.code, exc.message, data={"format": format_ref(found.format)}) from exc


def near_match(group: Group, data: bytes) -> None:
    """Raise `bank_format_changed` when the file looks like one of the group's formats with a
    named difference; return when nothing is close. Never raised without a reason."""
    text, chain_encoding = decode_chain(data)
    delimiter = guess_delimiter(text)
    try:
        rows = split_rows(text, delimiter)
        index = find_header(rows)
        if index is None:
            return
        file_columns = header_columns(rows[index].cells)
    except LedgerError:
        return
    file_norm = {normalise_header(c): c for c in file_columns}
    best: tuple[int, int, BankFormat] | None = None
    for fmt in BankFormat.objects.filter(group=group):
        stored = {normalise_header(c) for c in fmt.columns}
        shared = len(stored & set(file_norm))
        if stored and shared * 2 >= len(stored):
            key = (shared, -fmt.pk)
            if best is None or key > best[:2]:
                best = (shared, -fmt.pk, fmt)
    if best is None:
        return
    fmt = best[2]
    stored_shown = {normalise_header(c): c for c in fmt.columns}
    mapped_set = set(mapped_columns(fmt.mapping))
    missing_keys = [k for k in stored_shown if k not in file_norm]
    missing_keys.sort(key=lambda k: (k not in mapped_set, list(stored_shown).index(k)))
    missing = [stored_shown[k] for k in missing_keys]
    added = [file_norm[k] for k in file_norm if k not in stored_shown]
    delimiter_diff = None
    encoding_diff = None
    if not missing and not added:
        if delimiter != fmt.mapping["delimiter"]:
            delimiter_diff = {"expected": fmt.mapping["delimiter"], "found": delimiter}
        elif fmt.mapping.get("encoding") and decode_as(data, fmt.mapping["encoding"]) is None:
            encoding_diff = {"expected": fmt.mapping["encoding"], "found": chain_encoding}
        else:
            return  # no reason we can name: not a near match
    if missing:
        named = [c for c in missing if normalise_header(c) in mapped_set] or missing
        reason = "the file has no column " + ", ".join(repr(c) for c in named)
    elif added:
        reason = "the file has new columns " + ", ".join(repr(c) for c in added)
    elif delimiter_diff:
        reason = (
            f"columns are separated by {_show(delimiter)} here, "
            f"{_show(fmt.mapping['delimiter'])} in the format"
        )
    else:
        reason = f"the file is not {fmt.mapping['encoding']} text"
    raise LedgerError(
        "bank_format_changed",
        f"This looks like {fmt.name}, but {reason}",
        data={
            "format": format_ref(fmt),
            "missing": missing,
            "added": added,
            "delimiter": delimiter_diff,
            "encoding": encoding_diff,
        },
    )


def _show(delimiter: str) -> str:
    return "tab" if delimiter == "\t" else repr(delimiter)


def touch(fmt: BankFormat) -> None:
    BankFormat.objects.filter(pk=fmt.pk).update(last_used_at=timezone.now())


def display_column(name: str | None, columns: list[str]) -> str | None:
    """A normalised column name → its spelling in the file (`a/b` pairs part by part)."""
    if name is None:
        return None
    shown = {normalise_header(c): c for c in columns}
    return "/".join(shown.get(part, part) for part in name.split("/"))


def display_mapping(mapping: dict, columns: list[str]) -> dict:
    """The stored mapping with every column in the file's own spelling, for the wizard."""
    out = dict(mapping)
    out["date_column"] = display_column(mapping["date_column"], columns)
    amount = dict(mapping["amount"])
    for key in ("column", "debit", "credit"):
        if key in amount:
            amount[key] = display_column(amount[key], columns)
    out["amount"] = amount
    out["description_columns"] = [
        display_column(c, columns) for c in mapping["description_columns"]
    ]
    for key in OPTIONAL_COLUMNS:
        out[key] = display_column(mapping[key], columns)
    return out
