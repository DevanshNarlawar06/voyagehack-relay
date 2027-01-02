"""Read uploaded CSV, Excel and ZIP files into plain rows of text.

Uploads are untrusted: every size is capped while reading, not from what the file claims, and a
file that cannot be read is reported instead of failing the whole import.
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Any

from openpyxl import load_workbook

MB = 1024 * 1024
MAX_FILE_BYTES = 10 * MB
MAX_TOTAL_BYTES = 50 * MB  # after unzipping
MAX_FILES = 500
MAX_ROWS = 5_000
MAX_COLUMNS = 200
RESUME_TYPES = {".pdf", ".txt"}


class ImportRefused(ValueError):
    """The upload as a whole cannot be used. The message is safe to show."""


class _Unreadable(ValueError):
    """One file cannot be used. The message is safe to show."""


@dataclass(frozen=True)
class RawTable:
    """One sheet or CSV: its name and its rows, with 1-based line numbers."""

    source: str
    rows: list[tuple[int, list[str]]]


@dataclass
class Upload:
    """Everything found in the upload."""

    tables: list[RawTable] = field(default_factory=list)
    resumes: dict[str, bytes] = field(default_factory=dict)  # lower-case file name -> content
    left_out: list[tuple[str, str]] = field(default_factory=list)  # (file, why)


def _text(value: Any) -> str:
    """A cell as text. Dates become ISO, and whole numbers lose the `.0` Excel gives them."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    lines = str(value).replace("\x00", "").splitlines()  # a resume in a cell needs its lines
    return "\n".join(line for raw in lines if (line := " ".join(raw.split())))


def _numbered(rows: Iterable[Sequence[Any]]) -> list[tuple[int, list[str]]]:
    out: list[tuple[int, list[str]]] = []
    for number, row in enumerate(rows, 1):
        cells = [_text(cell) for cell in row[:MAX_COLUMNS]]
        if any(cells):
            out.append((number, cells))
        if len(out) > MAX_ROWS + 10:  # a few title lines are allowed above the header
            raise _Unreadable(f"It has more than {MAX_ROWS:,} rows. Please split it.")
    return out


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _csv(name: str, data: bytes) -> list[RawTable]:
    text = _decode(data)
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(",;\t|", key=first.count)
    try:
        rows = _numbered(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error:
        raise _Unreadable("It is not a readable CSV file.") from None
    return [RawTable(name, rows)]


def _check_expanded(archive: zipfile.ZipFile) -> None:
    if sum(info.file_size for info in archive.infolist()) > MAX_TOTAL_BYTES:
        raise _Unreadable("It is too large once opened.")


def _excel(name: str, data: bytes) -> list[RawTable]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _check_expanded(archive)
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            tables = []
            for sheet in book.worksheets:
                rows = _numbered(sheet.iter_rows(values_only=True))
                if rows:
                    source = name if len(book.worksheets) == 1 else f"{name} ({sheet.title})"
                    tables.append(RawTable(source, rows))
            return tables
        finally:
            book.close()
    except _Unreadable:
        raise
    except Exception:  # openpyxl raises many kinds of error on a damaged file
        raise _Unreadable("It is not a readable Excel file.") from None


def _add(found: Upload, name: str, data: bytes) -> None:
    kind = PurePosixPath(name).suffix.lower()
    try:
        if len(data) > MAX_FILE_BYTES:
            raise _Unreadable("It is larger than 10 MB.")
        if kind == ".csv":
            found.tables += _csv(name, data)
        elif kind == ".xlsx":
            found.tables += _excel(name, data)
        elif kind == ".xls":
            raise _Unreadable("This is the old Excel format. Please save it as .xlsx.")
        elif kind in RESUME_TYPES:
            key = PurePosixPath(name).name.lower()
            if key in found.resumes:
                raise _Unreadable("Another file has the same name.")
            found.resumes[key] = data
        else:
            raise _Unreadable("Relay reads .csv and .xlsx files, and PDF or text resumes.")
    except _Unreadable as exc:
        found.left_out.append((name, str(exc)))


def _unzip(found: Upload, name: str, data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [
                e
                for e in archive.infolist()
                if not e.is_dir()
                and "__MACOSX" not in e.filename
                and not PurePosixPath(e.filename).name.startswith((".", "~$"))
            ]
            if len(entries) > MAX_FILES:
                raise ImportRefused(f"{name} has more than {MAX_FILES} files. Please split it.")
            total = 0
            for entry in entries:
                if entry.flag_bits & 0x1:
                    found.left_out.append((entry.filename, "It is protected with a password."))
                    continue
                with archive.open(entry) as stream:
                    content = stream.read(MAX_FILE_BYTES + 1)
                total += len(content)
                if total > MAX_TOTAL_BYTES:
                    raise ImportRefused(f"{name} is too large once opened. Please split it.")
                _add(found, entry.filename, content)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, OSError, RuntimeError):
        raise ImportRefused(f"{name} is not a readable ZIP file.") from None
    except Exception as exc:
        if isinstance(exc, ImportRefused):
            raise
        raise ImportRefused(f"{name} is damaged and could not be opened.") from None


def read_files(files: Sequence[tuple[str, bytes]]) -> Upload:
    """Read every uploaded file, opening ZIPs one level deep."""
    if not files:
        raise ImportRefused("Please choose at least one file.")
    if sum(len(data) for _, data in files) > MAX_TOTAL_BYTES:
        raise ImportRefused("These files are too large together. Please import them in parts.")
    found = Upload()
    for name, data in files:
        if PurePosixPath(name).suffix.lower() == ".zip":
            _unzip(found, name, data)
        else:
            _add(found, name, data)
    return found
