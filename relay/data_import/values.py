"""Turn the text in a cell into a checked value.

Messages never repeat what the cell said, because they are shown on screen and may hold an
identity or bank number.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from relay.db import models as m

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PAN = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
_NUMERIC = re.compile(r"^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})$")
_ISO = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ].*)?$")
_NAMED = ("%d %b %Y", "%d %B %Y", "%d %b %y", "%b %d %Y", "%B %d %Y")
_YES = {"yes", "y", "true", "1", "agreed", "given"}
_STATUS = {
    m.EmployeeState.ACTIVE: {
        "active", "working", "confirmed", "probation", "on probation", "permanent", "employed",
    },
    m.EmployeeState.NOTICE: {"notice", "on notice", "notice period", "serving notice", "resigned"},
    m.EmployeeState.EXITED: {
        "exited", "left", "inactive", "terminated", "separated", "relieved", "ex employee",
    },
}  # fmt: skip


class BadValue(ValueError):
    """The cell cannot be used. The message is safe to show."""


def month_first(cells: Iterable[str]) -> bool:
    """Whether a column writes 12/31/2026 and not 31/12/2026. Day first unless it cannot be."""
    day_first = month = False
    for cell in cells:
        if found := _NUMERIC.match(cell):
            day_first |= int(found[1]) > 12
            month |= int(found[2]) > 12
    return month and not day_first


def unclear_dates(cells: Iterable[str]) -> bool:
    """True when every numeric date in a column could be read both ways."""
    found = [f for cell in cells if (f := _NUMERIC.match(cell))]
    return bool(found) and all(int(f[1]) <= 12 and int(f[2]) <= 12 for f in found)


def read_date(cell: str, *, month_is_first: bool = False) -> date:
    """A date in the usual export formats."""
    try:
        if found := _ISO.match(cell):
            return date(int(found[1]), int(found[2]), int(found[3]))
        if found := _NUMERIC.match(cell):
            first, second, year = int(found[1]), int(found[2]), int(found[3])
            if year < 100:
                year += 2000 if year <= date.today().year % 100 + 5 else 1900
            return date(year, first, second) if month_is_first else date(year, second, first)
    except ValueError:
        raise BadValue("is not a real date") from None
    plain = " ".join(re.sub(r"[-/.,]", " ", cell).split())
    for pattern in _NAMED:
        try:
            return datetime.strptime(plain, pattern).date()
        except ValueError:
            continue
    raise BadValue("is not a date we can read")


def read_status(cell: str) -> m.EmployeeState:
    """Where someone is in their employment."""
    plain = " ".join(re.findall(r"[a-z]+", cell.lower()))
    for state, words in _STATUS.items():
        if plain in words:
            return state
    raise BadValue("is not a status we know. Use Active, On notice or Exited")


def read_pan(cell: str) -> str:
    """A PAN in its usual form."""
    pan = re.sub(r"\s", "", cell).upper()
    if not _PAN.match(pan):
        raise BadValue("does not look like a PAN")
    return pan


def read_ifsc(cell: str) -> str:
    """A bank branch code."""
    code = re.sub(r"\s", "", cell).upper()
    if not _IFSC.match(code):
        raise BadValue("does not look like an IFSC")
    return code


def read_aadhaar_last4(cell: str) -> str:
    """Only the last four digits. The full number is never kept (PRD data minimisation)."""
    digits = re.sub(r"[\s-]", "", cell)
    if not re.fullmatch(r"(?:\d{12}|[Xx*]{8}\d{4}|\d{4})", digits):
        raise BadValue("does not look like an Aadhaar number")
    return digits[-4:]


def read_account(cell: str) -> str:
    """A bank account number. Excel's 1.23E+11 has lost digits, so it is refused."""
    digits = re.sub(r"[\s-]", "", cell)
    if not re.fullmatch(r"\d{6,18}", digits):
        raise BadValue("is not a full account number")
    return digits


def read_pay(cell: str) -> int:
    """Yearly pay in whole rupees. Short forms like "18 LPA" are refused rather than guessed."""
    plain = re.sub(r"(?i)\b(?:inr|rs)\b\.?|₹|,|\s", "", cell)
    if not re.fullmatch(r"\d{4,10}(?:\.\d+)?", plain) or float(plain) > 1_000_000_000:
        raise BadValue("must be the yearly amount in rupees, such as 1800000")
    return int(Decimal(plain))


def read_days(cell: str) -> Decimal:
    """A leave balance in days."""
    try:
        days = Decimal(cell)
    except InvalidOperation:
        raise BadValue("is not a number of days") from None
    if not days.is_finite() or not 0 <= days <= 999:
        raise BadValue("must be between 0 and 999 days")
    return days.quantize(Decimal("0.1"))


def read_grade(cell: str) -> str:
    """A grade in Relay's form: G3, Grade 3 and 3 are the same."""
    found = re.fullmatch(r"(?i)(?:grade|g)?\s*-?\s*([1-9])", cell)
    if not found:
        raise BadValue("must be G1 to G9")
    return f"G{found[1]}"


def says_yes(cell: str) -> bool:
    """Whether a yes/no column says yes."""
    return cell.strip().lower() in _YES
