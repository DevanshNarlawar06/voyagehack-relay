"""IT rule functions (PRD 5.1 step 9). Pure: the spec table lives in definitions/tables/."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml

from relay.config import REPO_ROOT
from relay.core.errors import PermanentError

TABLE = REPO_ROOT / "definitions" / "tables" / "it_assets.yaml"


@cache
def _table(path: Path = TABLE) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data: dict[str, Any] = yaml.safe_load(handle)
    return data


def select_laptop(grade: str, picked: str | None = None) -> dict[str, Any]:
    """Laptop spec for a grade, or the one a person picked instead. Whether it needs an approver is
    the approvals pack's call."""
    table = _table()
    rows = table["rows"]
    row = rows.get(grade, rows["default"])
    if picked is not None:
        row = next((r for r in rows.values() if r["sku"] == picked), None)
        if row is None:
            raise PermanentError("that laptop is not in the table")
    return {"sku": row["sku"], "price_inr": int(row["price_inr"]), "sources": [table["source"]]}


def laptop_alternatives(refused: str | None) -> dict[str, Any]:
    """The other laptops in the table, cheapest first, for when one is refused."""
    prices = {r["sku"]: int(r["price_inr"]) for r in _table()["rows"].values()}
    prices.pop(str(refused), None)
    return {
        "choices": [
            {"value": sku, "label": f"{sku}, {format_inr(price)}"}
            for sku, price in sorted(prices.items(), key=lambda item: item[1])
        ]
    }


def format_inr(amount: int) -> str:
    """An amount the way it is written in India: ₹1,35,000."""
    digits = str(abs(amount))
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("-" if amount < 0 else "") + "₹" + ",".join([*groups, tail])
