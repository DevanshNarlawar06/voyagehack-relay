"""Checking a personal detail that someone typed in, before it goes on a record."""

from __future__ import annotations

import re
from datetime import date, datetime

_RULES = {
    "pan": (r"[A-Z]{5}[0-9]{4}[A-Z]", "a PAN has 5 letters, 4 digits and a letter"),
    "bank_account": (r"[0-9]{9,18}", "a bank account number has 9 to 18 digits"),
    "ifsc": (r"[A-Z]{4}0[A-Z0-9]{6}", "an IFSC code has 11 characters, like HDFC0001234"),
    "aadhaar_last4": (r"[0-9]{4}", "enter only the last four digits of the Aadhaar number"),
    "phone": (r"\+?[0-9][0-9 -]{7,16}", "enter a phone number with its digits only"),
    "email": (r"[^@\s]+@[^@\s]+\.[^@\s]+", "enter a full email address"),
    "full_name": (r"[^\d\n<>]{2,100}", "enter the full name, without numbers"),
}


def check_detail(name: str, value: str) -> None:
    """Raise ValueError, in words a person can act on, if `value` can't be a `name`.

    The value is never part of the message.
    """
    if name == "dob":
        try:
            born = datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            raise ValueError("enter the date of birth as year-month-day") from None
        if not date(1930, 1, 1) <= born <= date.today():
            raise ValueError("that date of birth can't be right")
        return
    pattern, message = _RULES[name]
    if not re.fullmatch(pattern, value):
        raise ValueError(message)
