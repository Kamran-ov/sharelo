"""067: a table is refused while it is read, before it is large in memory. Real zips and files,
not patched limits, except where a test says so."""

import io
import re
import tracemalloc
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from importers import limits
from importers.banks import xlsx
from importers.banks.common import split_rows
from importers.splitwise.csv import parse_csv
from ledger.errors import LedgerError

HEAD = "Date,Description,Category,Cost,Currency,Ann,Bea"


def workbook(cells: list[tuple[int, str]], dimension: str = "") -> bytes:
    """An XLSX whose sheet holds one number per (row, column letters)."""
    from openpyxl import Workbook

    empty = io.BytesIO()
    Workbook().save(empty)
    out = io.BytesIO()
    rows = "".join(f'<row r="{r}"><c r="{c}{r}"><v>1</v></c></row>' for r, c in cells)
    with zipfile.ZipFile(empty) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = src.read(name).decode()
            if name.endswith("sheet1.xml"):
                data = re.sub(r"<dimension[^>]*/>", dimension, data)
                data = re.sub(r"<sheetData\s*/>|<sheetData>.*</sheetData>", "@@", data, flags=re.S)
                data = data.replace("@@", f"<sheetData>{rows}</sheetData>")
            dst.writestr(name, data)
    return out.getvalue()


def refused(call) -> str:
    with pytest.raises(LedgerError) as e:
        call()
    assert e.value.code == "file_too_large", e.value
    return e.value.message


def peak_mib(call) -> float:
    tracemalloc.start()
    try:
        call()
        return tracemalloc.get_traced_memory()[1] / 1024 / 1024
    finally:
        tracemalloc.stop()


def test_a_small_xlsx_with_very_wide_rows_is_refused_at_the_first_one():
    """4,000 rows with one cell in the last column: 25 KB that took 584 MB (finding 5)."""
    data = workbook([(n, "XFD") for n in range(1, 4001)])
    assert len(data) < 40_000
    message = []
    peak = peak_mib(lambda: message.append(refused(lambda: xlsx.read_rows(data, "Sheet"))))
    assert "200 columns" in message[0]
    assert peak < 20


def test_xlsx_at_both_limits_is_read_in_bounded_memory():
    data = workbook([(n, "GR") for n in range(1, limits.MAX_ROWS + 1)])  # GR = column 200
    rows = []
    peak = peak_mib(lambda: rows.extend(xlsx.read_rows(data, "Sheet")))
    assert (len(rows), len(rows[0].cells), rows[-1].cells[-1]) == (20_000, 200, "1")
    assert peak < 90


def test_xlsx_column_201_and_row_20001_are_refused():
    assert "200 columns" in refused(lambda: xlsx.read_rows(workbook([(1, "GS")]), "Sheet"))
    data = workbook([(1, "A"), (limits.MAX_ROWS + 1, "A")])
    assert "20,000 rows" in refused(lambda: xlsx.read_rows(data, "Sheet"))
    assert len(xlsx.read_rows(workbook([(1, "A"), (limits.MAX_ROWS, "A")]), "Sheet")) == 2


def test_xlsx_that_claims_to_be_wide_is_read_as_what_it_holds():
    """Excel writes such a size after a whole column was formatted: not a reason to refuse."""
    data = workbook([(1, "A"), (2, "C")], dimension='<dimension ref="A1:XFD1048576"/>')
    assert [r.cells for r in xlsx.read_rows(data, "Sheet")] == [["1"], ["", "", "1"]]


@pytest.mark.parametrize("delimiter", [",", ";"])
def test_bank_csv_limits(delimiter):
    wide = delimiter.join(["x"] * 200)
    assert len(split_rows(wide, delimiter)[0].cells) == 200
    assert "200 columns" in refused(lambda: split_rows(wide + delimiter + "x", delimiter))
    line = f"a{delimiter}b\n"
    assert len(split_rows(line * 20_000, delimiter)) == 20_000
    assert "20,000 rows" in refused(lambda: split_rows(line * 20_001, delimiter))


def splitwise(rows: int, people: str = "Ann,Bea") -> bytes:
    """`rows` lines in all, header and total included."""
    body = ["2026-01-01,a,General,1.00,EUR,0.50,-0.50"] * (rows - 2)
    total = (rows - 2) * 50
    last = f"2026-01-01,Total balance, , ,EUR,{total / 100:.2f},-{total / 100:.2f}"
    head = HEAD.replace("Ann,Bea", people)
    return "\n".join([head, *body, last]).encode()


def test_splitwise_csv_limits():
    assert len(parse_csv(splitwise(20_000)).rows) == 19_998
    assert "20,000 rows" in refused(lambda: parse_csv(splitwise(20_001)))
    people = ",".join(f"P{n}" for n in range(196))  # 5 columns before them
    assert "200 columns" in refused(lambda: parse_csv(splitwise(3, people)))


@pytest.mark.django_db
def test_an_over_long_cell_is_400_on_both_csv_routes(world, api_a):
    text = f"{HEAD}\n2026-01-01,{'x' * 200_000},General,1.00,EUR,0.50,-0.50\n".encode()

    def send(url):
        return api_a.post(url, {"file": SimpleUploadedFile("a.csv", text)}, format="multipart")

    r = send(f"/api/groups/{world.home.id}/splitwise-csv/preview")
    assert r.status_code == 400 and "not readable CSV" in r.json()["detail"]
    r = send("/api/bank-formats/sniff")
    assert r.status_code == 400 and "not readable CSV" in r.json()["detail"]


@pytest.mark.django_db
def test_too_many_rows_is_named_through_a_bank_import(world, api_a):
    """The import used to turn every read error into "the columns do not match"."""
    from tests.bank_formats_kit import make_format, read

    fmt = make_format(world.a, "revolut")
    line = read("revolut_2026_09.csv").splitlines(keepends=True)[1]
    data = read("revolut_2026_09.csv") + b"\n" + line.strip() + b"\n"
    many = data + (b",".join([b""] * 9) + b"x\n") * 20_000
    r = api_a.post(
        f"/api/groups/{world.home.id}/bank-imports/",
        {"file": SimpleUploadedFile("a.csv", many), "format": fmt.id},
        format="multipart",
    )
    assert (r.status_code, r.json()["code"]) == (400, "file_too_large"), r.content
    assert "20,000 rows" in r.json()["detail"]
