"""Reading another system's files: formats, column names, dates and refusals. No database."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime

import pytest
from openpyxl import Workbook

from relay.data_import import values as v
from relay.data_import.columns import KINDS, Choice, missing, normal, recognise, specs
from relay.data_import.tables import MAX_FILE_BYTES, ImportRefused, RawTable, read_files

STAFF = "Emp ID,Employee Name,Date of Joining (DOJ),Designation\nE1,Asha Rao,01/04/2024,Analyst\n"


def _xlsx(*rows: list[object]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def _only(name: str, data: bytes) -> RawTable:
    found = read_files([(name, data)])
    assert len(found.tables) == 1, found.left_out
    return found.tables[0]


def test_a_csv_is_recognised_by_its_column_names() -> None:
    table = recognise(_only("staff.csv", STAFF.encode()))
    assert table.kind == "employees"
    assert table.columns == ["employee_code", "full_name", "joining_date", "role_title"]
    assert table.rows[0][1]["full_name"] == "Asha Rao"


@pytest.mark.parametrize("delimiter", [";", "\t", "|"])
def test_other_separators_are_read(delimiter: str) -> None:
    table = recognise(_only("staff.csv", STAFF.replace(",", delimiter).encode("utf-16")))
    assert table.kind == "employees"


def test_excel_dates_numbers_and_title_lines() -> None:
    data = _xlsx(
        ["Employee master, exported 2 January"],
        [],
        ["Employee Code", "Name", "DOJ", "Department"],
        [1001.0, "Asha Rao", datetime(2024, 4, 1), "Finance"],
    )
    table = recognise(_only("staff.xlsx", data))
    number, cells = table.rows[0]
    assert cells == {
        "employee_code": "1001", "full_name": "Asha Rao", "joining_date": "2024-04-01",
        "department": "Finance",
    }  # fmt: skip
    assert number == 4  # the row number Excel shows


def test_a_zip_holds_tables_and_resumes() -> None:
    found = read_files(
        [
            (
                "all.zip",
                _zip({"hr/staff.csv": STAFF.encode(), "cv/Asha.PDF": b"%PDF", "a.docx": b"x"}),
            )
        ]
    )
    assert [t.source for t in found.tables] == ["hr/staff.csv"]
    assert list(found.resumes) == ["asha.pdf"]
    assert [name for name, _ in found.left_out] == ["a.docx"]


def test_bad_files_are_reported_and_not_fatal() -> None:
    found = read_files([("old.xls", b"x"), ("broken.xlsx", b"x"), ("staff.csv", STAFF.encode())])
    assert len(found.tables) == 1
    assert [name for name, _ in found.left_out] == ["old.xls", "broken.xlsx"]


def test_a_zip_bomb_and_a_damaged_zip_are_refused() -> None:
    bomb = _zip({f"{i}.csv": b"0" * MAX_FILE_BYTES for i in range(6)})
    with pytest.raises(ImportRefused, match="too large"):
        read_files([("bomb.zip", bomb)])
    with pytest.raises(ImportRefused, match="not a readable ZIP"):
        read_files([("x.zip", b"nope")])
    with pytest.raises(ImportRefused, match="at least one"):
        read_files([])


@pytest.mark.parametrize(
    ("header", "kind"),
    [
        ("Employee ID,Employee Name,EL,CL,SL", "leave"),
        ("Employee ID,Employee Name,DOJ,EL", "employees"),
        ("Candidate Name,Candidate Email,Expected Joining Date,Offered CTC", "new_hires"),
        ("Applicant Name,Email,Applied For,Resume", "applicants"),
        ("Colour,Size", None),
    ],
)
def test_kinds_are_told_apart(header: str, kind: str | None) -> None:
    assert recognise(_only("x.csv", f"{header}\na,b,c,d,e\n".encode())).kind == kind


def test_hr_can_correct_a_column_and_the_kind() -> None:
    raw = _only("x.csv", b"Emp ID,Name,DOJ,Squad,Dept\nE1,A B,2024-01-01,Blue,Ops\n")
    table = recognise(raw, Choice(columns={"Squad": "department", "Name": ""}))
    assert table.columns == ["employee_code", None, "joining_date", "department", None]
    assert missing(table) == ["Full name"]
    assert recognise(raw, Choice(kind="leave")).kind == "leave"


def test_every_known_column_name_is_written_in_its_plain_form() -> None:
    for kind in KINDS:
        for spec in specs()[kind].fields.values():
            assert all(name == normal(name) for name in spec.names), spec.label


def test_dates_follow_the_whole_column() -> None:
    assert v.month_first(["01/02/2026", "12/31/2026"])
    assert not v.month_first(["01/02/2026", "31/12/2026"])
    assert v.unclear_dates(["01/02/2026"]) and not v.unclear_dates(["2026-01-02", ""])
    assert v.read_date("05/04/2026") == date(2026, 4, 5)
    assert v.read_date("05/04/2026", month_is_first=True) == date(2026, 5, 4)
    for written in ("05-Apr-2026", "5 April 2026", "2026-04-05T00:00:00", "05.04.26"):
        assert v.read_date(written) == date(2026, 4, 5)
    for wrong in ("31/02/2026", "soon"):
        with pytest.raises(v.BadValue):
            v.read_date(wrong)


def test_sensitive_values_are_checked_and_never_repeated() -> None:
    assert v.read_aadhaar_last4("2345 6789 0123") == "0123"
    assert v.read_pan("abcpr1234k") == "ABCPR1234K"
    for read, wrong in ((v.read_pan, "12"), (v.read_account, "1.23E+11"), (v.read_ifsc, "HDFC")):
        with pytest.raises(v.BadValue) as caught:
            read(wrong)
        assert wrong not in str(caught.value)


def test_pay_grades_and_status() -> None:
    assert v.read_pay("₹18,00,000") == 1_800_000
    with pytest.raises(v.BadValue):
        v.read_pay("18 LPA")
    assert v.read_grade("Grade 3") == v.read_grade("3") == "G3"
    assert v.read_status("Ex-Employee").value == "exited"
    with pytest.raises(v.BadValue):
        v.read_status("On sabbatical")


def test_only_a_resume_keeps_its_line_breaks() -> None:
    data = b"Name,Email,Applied\nFor,Resume Text\n".replace(b"Applied\nFor", b'"Applied\nFor"')
    table = recognise(_only("x.csv", data + b'"A\nB",a@b.test,Lead,"One\nTwo"\n'))
    assert table.kind == "applicants"
    assert table.rows[0][1]["full_name"] == "A B"
    assert table.rows[0][1]["resume_text"] == "One\nTwo"
