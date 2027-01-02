"""Recognise what a table holds and what each column means, from `definitions/imports/`."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field

from relay.config import REPO_ROOT
from relay.data_import.tables import RawTable

COLUMNS_FILE = REPO_ROOT / "definitions" / "imports" / "columns.yaml"
Kind = Literal["employees", "leave", "new_hires", "applicants"]
KINDS: tuple[Kind, ...] = get_args(Kind)
_LEAVE = {"earned", "casual", "sick"}
_WORK = {"email", "role_title", "department", "joining_date", "manager"}
_HEADER_SEARCH = 10


class FieldSpec(BaseModel):
    """One thing Relay can store, and the column names it goes by elsewhere."""

    model_config = ConfigDict(extra="forbid")

    label: str
    required: bool = False
    names: list[str] = Field(min_length=1)


class KindSpec(BaseModel):
    """One kind of table."""

    label: str
    fields: dict[str, FieldSpec]


class Choice(BaseModel):
    """What HR changed by hand for one table."""

    model_config = ConfigDict(extra="forbid")

    kind: Kind | None = None
    columns: dict[str, str] = Field(default_factory=dict)  # header -> field, or "" to leave it out


@dataclass(frozen=True)
class Table:
    """A recognised table. `columns` is the field per column, or None when it is left out."""

    source: str
    kind: Kind | None
    headers: list[str]
    columns: list[str | None]
    rows: list[tuple[int, dict[str, str]]]


@lru_cache
def specs() -> dict[Kind, KindSpec]:
    """The kinds of table, with `from:` fields filled in from the kind they point to."""
    raw = yaml.safe_load(COLUMNS_FILE.read_text(encoding="utf-8"))
    out: dict[Kind, KindSpec] = {}
    for kind in KINDS:
        fields = {}
        for name, spec in raw[kind]["fields"].items():
            base = raw[spec["from"]]["fields"][name] if "from" in spec else {}
            own = {k: v for k, v in spec.items() if k != "from"}
            inherited = {k: v for k, v in base.items() if k != "required"}
            fields[name] = FieldSpec.model_validate(inherited | own)
        out[kind] = KindSpec(label=raw[kind]["label"], fields=fields)
    return out


def normal(header: str) -> str:
    """A header in the form the definitions use: lower case, words only."""
    return " ".join(re.findall(r"[a-z0-9]+", header.lower()))


def _match(headers: list[str], kind: Kind) -> list[str | None]:
    """The field for each header. A field is used once, by the name listed first for it."""
    plain = [(normal(h), normal(re.sub(r"\(.*?\)", " ", h))) for h in headers]
    found: list[str | None] = [None] * len(headers)
    for name, spec in specs()[kind].fields.items():
        for wanted in spec.names:
            at = next((i for i, p in enumerate(plain) if wanted in p and found[i] is None), None)
            if at is not None:
                found[at] = name
                break
    return found


def _cell(name: str, text: str) -> str:
    """Only a resume keeps its line breaks."""
    return text if name == "resume_text" else " ".join(text.split())


def _has_name(fields: set[str]) -> bool:
    return "full_name" in fields or "first_name" in fields


def _guess(headers: list[str]) -> Kind | None:
    """What a table holds, from the columns it has."""
    has = {kind: {f for f in _match(headers, kind) if f} for kind in KINDS}
    staff = has["employees"]
    if "employee_code" in staff:
        if staff & _LEAVE and not staff & _WORK:
            return "leave"
        return "employees" if _has_name(staff) else None
    applicant, hire = has["applicants"], has["new_hires"]
    if {"email", "joining_date"} <= hire and _has_name(hire):
        return "new_hires"
    if {"email", "job"} <= applicant and _has_name(applicant):
        return "applicants"
    return None


def _header_at(table: RawTable) -> int:
    """Exports often start with a title. The header is the early line with most known columns."""
    scores = [
        max(sum(f is not None for f in _match(cells, kind)) for kind in KINDS)
        for _, cells in table.rows[:_HEADER_SEARCH]
    ]
    return scores.index(max(scores)) if scores else 0


def recognise(table: RawTable, choice: Choice | None = None) -> Table:
    """Work out what a table is. HR's own choices win over the guess."""
    choice = choice or Choice()
    if not table.rows:
        return Table(table.source, None, [], [], [])
    at = _header_at(table)
    headers = [" ".join(h.split()) for h in table.rows[at][1]]
    kind = choice.kind or _guess(headers)
    columns: list[str | None] = [None] * len(headers)
    if kind is not None:
        columns = _match(headers, kind)
        for i, header in enumerate(headers):
            if header in choice.columns:
                picked = choice.columns[header]
                picked = picked if picked in specs()[kind].fields else ""
                if picked:  # a field comes from one column, so take it from any other
                    columns = [None if c == picked else c for c in columns]
                columns[i] = picked or None
    rows = [
        (number, {f: _cell(f, c) for f, c in zip(columns, cells, strict=False) if f and c})
        for number, cells in table.rows[at + 1 :]
    ]
    return Table(table.source, kind, headers, columns, rows)


def missing(table: Table) -> list[str]:
    """Labels of the required columns this table does not have."""
    if table.kind is None:
        return []
    have = {c for c in table.columns if c}
    if "first_name" in have:
        have.add("full_name")
    fields: Mapping[str, FieldSpec] = specs()[table.kind].fields
    return [s.label for name, s in fields.items() if s.required and name not in have]
