"""Resume text: reading it from a PDF and hiding who it is about before any agent sees it."""

from __future__ import annotations

import io
import re

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_CHARS = 20_000
MIN_CHARS = 80
MAX_PAGES = 10
_LABELS = (
    "address|permanent address|current address|date of birth|dob|birth date|age|gender|sex|"
    "marital status|religion|caste|category|nationality|native place|hometown|"
    "father'?s name|mother'?s name|husband'?s name|spouse|photo|passport(?: no)?"
)
_PERSONAL_LINE = re.compile(rf"^\W*(?:{_LABELS})\s*[:\-\u2013].*$", re.I | re.M)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_LINK = re.compile(r"\b(?:https?://|www\.)\S+|\b(?:linkedin|github)\.com/\S+", re.I)
_PHONE = re.compile(r"(?<!\w)\+?\d[\d ()-]{8,16}\d(?!\w)")
_SAYS_SOMETHING = re.compile(r"\w(?<!\[name)(?<!\[hidden)(?!\w*\])")
_YEARS = re.compile(r"^\D*(?:19|20)\d{2}\D+(?:19|20)\d{2}\D*$")


class UnreadableResume(ValueError):
    """The file has no text to read. The message is safe to show."""


def pdf_text(data: bytes) -> str:
    """The text of a PDF. A scan has none, and is refused rather than guessed at."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UnreadableResume("This PDF has a password. Please paste the text instead.")
        pages = [page.extract_text() or "" for page in reader.pages[:MAX_PAGES]]
    except (PyPdfError, ValueError, KeyError, TypeError, RecursionError) as exc:
        if isinstance(exc, UnreadableResume):
            raise
        raise UnreadableResume("This PDF could not be read. Please paste the text.") from None
    return clean("\n".join(pages))


def clean(text: str) -> str:
    """Tidy the text and refuse one that is too short to be a resume."""
    lines = (" ".join(line.split()) for line in text.replace("\x00", "").splitlines())
    tidy = "\n".join(line for line in lines if line)[:MAX_CHARS]
    if len(tidy) < MIN_CHARS:
        raise UnreadableResume(
            "There is too little text to read. If this is a scan or photo, please paste the text."
        )
    return tidy


def without_name(text: str, full_name: str, instead: str) -> str:
    """Replace a person's name, whole or in part, wherever it stands as its own word."""
    for name in [full_name, *(p for p in full_name.split() if len(p) > 1)]:
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", instead, text, flags=re.I)
    return text


def hide_identity(text: str, full_name: str) -> str:
    """Remove name, contact details, address, birth date and other personal lines.

    What is left is the work: jobs, skills and education. This is best effort on free text, which
    is why a person also sees the original before deciding anything.
    """
    hidden = _PERSONAL_LINE.sub("", text)
    hidden = _EMAIL.sub("[hidden]", _LINK.sub("[hidden]", hidden))
    hidden = _PHONE.sub(lambda m: m[0] if _YEARS.match(m[0]) else "[hidden]", hidden)
    hidden = without_name(hidden, full_name, "[name]")
    return "\n".join(line for line in hidden.splitlines() if _SAYS_SOMETHING.search(line))
