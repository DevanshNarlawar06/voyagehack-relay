"""Write `web/public/samples/another-hr-system.zip`: a made-up export to try the import with.

Everyone in it is invented. A few rows are wrong on purpose, to show what the check finds.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date

from openpyxl import Workbook

from relay.config import REPO_ROOT

OUT = REPO_ROOT / "web" / "public" / "samples" / "another-hr-system.zip"
STAMP = (2027, 1, 1, 0, 0, 0)  # so running it again changes little
HEAD = [
    "Employee Number", "Employee Name", "Official Email ID", "Mobile Number", "Date of Joining",
    "Designation", "Department", "Office Location", "Band", "Direct Manager Employee Id",
    "Employee Status", "Last Working Day", "Date of Birth", "PAN Number", "Annual CTC", "Blood Group",
]  # fmt: skip
PEOPLE: list[tuple[str, str, date | None, str, str, str, str, str, str]] = [
    # code, name, joined, role, department, city, band, manager, status
    ("DX2001", "Radhika Menon", date(2018, 4, 2), "Head of Holidays", "Holidays", "Gurugram", "G5", "", "Active"),
    ("DX2002", "Sameer Kulkarni", date(2021, 7, 19), "Holiday Consultant", "Holidays", "Gurugram", "G2", "DX2001", "Active"),
    ("DX2003", "Nandini Rao", date(2022, 1, 10), "Holiday Consultant", "Holidays", "Gurugram", "G2", "DX2001", "Active"),
    ("DX2004", "Imran Sheikh", date(2023, 9, 4), "Itinerary Planner", "Holidays", "Gurugram", "G2", "DX2001", "On Notice"),
    ("DX2005", "Gauri Deshmukh", date(2017, 11, 13), "Head of Air Ticketing", "Air", "Mumbai", "G5", "", "Active"),
    ("DX2006", "Peter D'Souza", date(2020, 2, 3), "Ticketing Lead", "Air", "Mumbai", "G3", "DX2005", "Active"),
    ("DX2007", "Shalini Verma", date(2024, 6, 17), "Ticketing Executive", "Air", "Mumbai", "G1", "DX2006", "Active"),
    ("DX2008", "Varun Bhatia", date(2024, 8, 26), "Ticketing Executive", "Air", "Mumbai", "G1", "DX2006", "Active"),
    ("DX2009", "Mehul Trivedi", date(2019, 3, 11), "Ticketing Executive", "Air", "Mumbai", "G1", "DX2006", "Exited"),
    ("DX2010", "Ritu Saxena", date(2016, 5, 23), "Head of Partner Support", "Partner Support", "Bengaluru", "G5", "", "Active"),
    ("DX2011", "Ashwin Pai", date(2022, 10, 31), "Support Specialist", "Partner Support", "Bengaluru", "G2", "DX2010", "Active"),
    ("DX2012", "Fatima Ansari", None, "Support Specialist", "Partner Support", "Bengaluru", "G2", "DX2010", "Active"),
]  # fmt: skip
LAST_DAY = {"DX2004": date(2027, 2, 12), "DX2009": date(2026, 8, 28)}
RESUME = """{name}
Experience
Travel operations manager, Coral Route Holidays, 2018 to 2026
Led a team of 14 handling bookings, refunds and airline disruptions in two shifts
Cut the average refund time from nine days to four
Worked every day in a booking system and a shared ticket queue
Languages
Speaks Hindi and English
"""


def _staff() -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Employee Master"
    sheet.append(["Employee Master Report"])
    sheet.append([])
    sheet.append(HEAD)
    for i, (code, name, joined, role, dept, city, band, boss, status) in enumerate(PEOPLE):
        handle = name.lower().replace("'", "").replace(" ", ".")
        pan = "12AB" if code == "DX2008" else f"AAAP{name.split()[-1][0]}{1000 + i}K"
        sheet.append([
            code, name, f"{handle}@tbo-demo.test", f"90000{20010 + i}", joined, role, dept, city,
            band, boss, status, LAST_DAY.get(code), date(1985 + i, 1 + i % 12, 3 + i), pan,
            600_000 * int(band[1]), "O+",
        ])  # fmt: skip
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _csv(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue()


def build() -> bytes:
    """The whole archive."""
    leave = [["Employee Id", "Employee Name", "EL", "CL", "SL"]] + [
        [p[0], p[1], str(4 + i * 1.5), str(i % 7), str(6 - i % 5)]
        for i, p in enumerate(PEOPLE)
        if p[8] != "Exited" and p[2]
    ]
    hires = [
        ["Candidate Name", "Personal Email", "Designation", "Grade", "Reporting Manager", "Expected Date of Joining", "Offered CTC"],
        ["Leena Fernandes", "leena.fernandes@applicant.test", "Holiday Consultant", "G2", "Radhika Menon", "15/03/2027", "12,00,000"],
        ["Aditya Kapoor", "aditya.kapoor@applicant.test", "Ticketing Executive", "G1", "Gauri Deshmukh", "22/03/2027", "7 LPA"],
    ]  # fmt: skip
    applicants = [
        ["Applicant Name", "Email", "Applied For", "Resume File", "Consent"],
        ["Manisha Chauhan", "manisha.chauhan@applicant.test", "Travel Operations Lead", "manisha_chauhan.txt", "Yes"],
        ["Devika Nambiar", "devika.nambiar@applicant.test", "Travel Operations Lead", "devika_nambiar.txt", "Yes"],
    ]  # fmt: skip
    files: list[tuple[str, bytes | str]] = [
        ("Employee Master.xlsx", _staff()),
        ("Leave Balances.csv", _csv(leave)),
        ("Accepted Offers.csv", _csv(hires)),
        ("Applicants.csv", _csv(applicants)),
        ("resumes/manisha_chauhan.txt", RESUME.format(name="Manisha Chauhan")),
        ("resumes/devika_nambiar.txt", RESUME.format(name="Devika Nambiar")),
    ]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files:
            archive.writestr(zipfile.ZipInfo(name, STAMP), data)
    return out.getvalue()


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(build())
