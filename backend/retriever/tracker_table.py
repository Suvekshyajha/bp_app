"""The tables behind "show my total listwise / itemwise": Markdown, built here from the records service's totals.

The numbers are added up in Python from rows the records service summed; nothing here is model text. Units are
never converted or mixed: a row with two units shows both ("130 rs; 5 usd"), and the final row adds each unit apart.
Names are the user's own words and go into a table, so every Markdown character in them is escaped.
"""

import re
from decimal import Decimal

import tracker_parse
import tracker_view

MAX_ITEM_ROWS = 60

_MARKDOWN = re.compile(r"([\\`*_\[\]<>|~])")


def cell(text: str) -> str:
    """A name safe inside a table cell: one line, no character that Markdown would act on."""

    return _MARKDOWN.sub(r"\\\1", " ".join(str(text or "").split()))


def _amounts(by_unit: dict[str, Decimal]) -> str:
    return "; ".join((tracker_parse._number(by_unit[unit]) + " " + unit).strip() for unit in sorted(by_unit)) or "-"


def _weight(by_unit: dict[str, Decimal]) -> Decimal:
    return sum(by_unit.values(), Decimal(0))  # only to order rows: units are never added into a shown total


def _sorted(rows: list[dict], how: str | None) -> list[dict]:
    if how == "high":
        return sorted(rows, key=lambda row: -_weight(row["by_unit"]))

    if how == "low":
        return sorted(rows, key=lambda row: _weight(row["by_unit"]))

    return rows


def _add(into: dict[str, Decimal], unit: str, total: Decimal) -> None:
    into[unit] = into.get(unit, Decimal(0)) + total


def _table(header: list[str], body: list[list[str]], last: list[str]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in body]
    lines.append("| " + " | ".join(last) + " |")

    return "\n".join(lines)


def _by_list(parts: list[tuple[dict, list[dict]]]) -> list[dict]:
    rows = []

    for entry, found in parts:
        by_unit: dict[str, Decimal] = {}

        for row in found:
            _add(by_unit, row["unit"], row["total"])

        rows.append({"name": entry["name"], "by_unit": by_unit, "count": sum(row["count"] for row in found)})

    return rows


def _by_item(parts: list[tuple[dict, list[dict]]]) -> list[dict]:
    rows = []

    for entry, found in parts:
        items: dict[str, dict] = {}

        for row in found:
            item = items.setdefault(row["category"], {"name": row["category"], "list": entry["name"], "by_unit": {}, "count": 0})
            _add(item["by_unit"], row["unit"], row["total"])
            item["count"] += row["count"]

        rows += sorted(items.values(), key=lambda item: item["name"].casefold())

    return rows


def _final(rows: list[dict]) -> tuple[dict[str, Decimal], int]:
    sums: dict[str, Decimal] = {}

    for row in rows:
        for unit, total in row["by_unit"].items():
            _add(sums, unit, total)

    return sums, sum(row["count"] for row in rows)


def list_table(parts: list[tuple[dict, list[dict]]], how: str | None = None) -> str:
    """One row per list, the lists with no records too (so "which list" also shows the empty ones)."""

    rows = _by_list(parts)
    sums, count = _final(rows)
    body = [[cell(row["name"]), _amounts(row["by_unit"]), str(row["count"])] for row in _sorted(rows, how)]

    return _table(["List", "Total", "Records"], body, ["**All lists**", "**" + _amounts(sums) + "**", f"**{count}**"])


def item_table(parts: list[tuple[dict, list[dict]]], how: str | None = None) -> str:
    """One row per item and list. A long table is cut after MAX_ITEM_ROWS rows, the final row still adds all."""

    rows = _by_item(parts)
    sums, count = _final(rows)
    shown = _sorted(rows, how)
    cut = len(shown) - MAX_ITEM_ROWS
    body = [[cell(row["name"]), cell(row["list"]), _amounts(row["by_unit"]), str(row["count"])] for row in shown[:MAX_ITEM_ROWS]]
    table = _table(["Item", "List", "Total", "Records"], body, ["**All items**", "", "**" + _amounts(sums) + "**", f"**{count}**"])

    return table + (f"\n\nShowing the first {MAX_ITEM_ROWS} of {len(shown)} items; the last row adds them all." if cut > 0 else "")


def build(view: str, parts: list[tuple[dict, list[dict]]], scope: str, *, how: str | None = None) -> str:
    """The reply for a view: parts is [(list, the rows of its totals)], scope the words for the title
    ("this month", "Groceries, this month"). No record at all gives the usual "No records found"."""

    if not any(found for _, found in parts):
        return tracker_parse.no_records(scope)

    if view == tracker_view.LIST:
        return f"Your totals by list ({scope}):\n\n" + list_table(parts, how)

    if view == tracker_view.ITEM:
        return f"Your totals by item ({scope}):\n\n" + item_table(parts, how)

    return (
        f"Your totals ({scope}):\n\nBy item:\n\n" + item_table(parts, how)
        + "\n\nBy list:\n\n" + list_table(parts, how)
    )
