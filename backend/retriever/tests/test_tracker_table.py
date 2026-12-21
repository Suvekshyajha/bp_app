"""The tables of totals: the numbers come from the records service, the sums and the Markdown are made here."""

from decimal import Decimal

import pytest

import tracker_parse
import tracker_table as table
import tracker_view as view


def rows(*items):
    """(category, unit, total, count) -> the rows tracker_repo.totals gives."""

    return [{"category": c, "unit": u, "total": Decimal(t), "count": n} for c, u, t, n in items]


def entry(name):
    return {"id": name.lower(), "name": name}


SHOP = [
    (entry("Expenses"), rows(("petrol", "rs", "400", 1))),
    (entry("Groceries"), rows(("bread", "rs", "50", 1), ("milk", "rs", "130", 2))),
    (entry("Lunch"), rows(("sushi", "rs", "500", 1))),
]


def lines(text):
    return text.split("\n")


def test_a_list_table_has_a_row_per_list_and_a_final_row_added_here():
    text = table.build(view.LIST, SHOP, "this month")

    assert text == (
        "Your totals by list (this month):\n\n"
        "| List | Total | Records |\n|---|---|---|\n"
        "| Expenses | 400 rs | 1 |\n| Groceries | 180 rs | 3 |\n| Lunch | 500 rs | 1 |\n"
        "| **All lists** | **1,080 rs** | **5** |"
    )


def test_an_item_table_names_the_list_of_every_item_and_adds_one_item_across_records():
    text = table.build(view.ITEM, SHOP, "all time")

    assert lines(text)[2:4] == ["| Item | List | Total | Records |", "|---|---|---|---|"]
    assert "| petrol | Expenses | 400 rs | 1 |" in text
    assert "| milk | Groceries | 130 rs | 2 |" in text  # two milk records, one row
    assert lines(text)[-1] == "| **All items** |  | **1,080 rs** | **5** |"


def test_the_same_item_in_two_lists_is_two_rows_each_with_its_list():
    parts = [(entry("Home"), rows(("milk", "rs", "60", 1))), (entry("Office"), rows(("milk", "rs", "40", 2)))]

    text = table.item_table(parts)

    assert "| milk | Home | 60 rs | 1 |" in text and "| milk | Office | 40 rs | 2 |" in text
    assert "**100 rs**" in text


def test_both_gives_the_item_table_then_the_list_table():
    text = table.build(view.BOTH, SHOP, "all time")

    assert text.startswith("Your totals (all time):\n\nBy item:\n\n| Item | List |")
    assert "\n\nBy list:\n\n| List | Total | Records |" in text
    assert text.index("By item:") < text.index("By list:")


def test_units_are_never_added_together_and_a_row_shows_each():
    parts = [(entry("Mixed"), rows(("coffee", "rs", "100", 1), ("coffee", "usd", "5", 1), ("tea", "rs", "20", 1)))]

    text = table.build(view.BOTH, parts, "all time")

    assert "| coffee | Mixed | 100 rs; 5 usd | 2 |" in text
    assert "| **All items** |  | **120 rs; 5 usd** | **3** |" in text
    assert "| Mixed | 120 rs; 5 usd | 3 |" in text


def test_a_record_with_no_unit_shows_just_the_number():
    parts = [(entry("Plain"), rows(("tea", "", "20.50", 1)))]

    assert "| tea | Plain | 20.5 | 1 |" in table.item_table(parts)


def test_a_list_with_no_records_is_still_a_row_in_the_list_table_but_not_in_the_item_table():
    parts = SHOP + [(entry("Empty"), [])]

    assert "| Empty | - | 0 |" in table.list_table(parts)
    assert "Empty" not in table.item_table(parts)


def test_nothing_at_all_says_no_records_for_the_period_in_the_usual_words():
    assert table.build(view.LIST, [(entry("A"), []), (entry("B"), [])], "last year") == tracker_parse.no_records("last year")
    assert table.build(view.BOTH, [], "this week") == "No records found for this week."


def test_most_and_least_order_the_rows_and_keep_the_final_row_last():
    high = lines(table.list_table(SHOP, "high"))
    low = lines(table.list_table(SHOP, "low"))

    assert [row.split("|")[1].strip() for row in high[2:5]] == ["Lunch", "Expenses", "Groceries"]
    assert [row.split("|")[1].strip() for row in low[2:5]] == ["Groceries", "Expenses", "Lunch"]
    assert high[-1] == low[-1] and high[-1].startswith("| **All lists**")


def test_the_item_table_is_in_list_order_then_alphabetical():
    parts = [(entry("B list"), rows(("zebra", "rs", "1", 1), ("apple", "rs", "2", 1))), (entry("A list"), rows(("mango", "rs", "3", 1)))]

    names = [row.split("|")[1].strip() for row in lines(table.item_table(parts))[2:5]]

    assert names == ["apple", "zebra", "mango"]  # the lists keep the order given, the items sort inside a list


@pytest.mark.parametrize("name, shown", [
    ("Fun | Stuff", "Fun \\| Stuff"),
    ("*bold* and _it_", "\\*bold\\* and \\_it\\_"),
    ("[link](http://x.test)", "\\[link\\](http://x.test)"),
    ("<b>tag</b>", "\\<b\\>tag\\</b\\>"),
    ("back\\slash", "back\\\\slash"),
    ("`code`", "\\`code\\`"),
    ("two\nlines   here", "two lines here"),
])
def test_names_cannot_break_the_table_or_inject_markdown(name, shown):
    assert table.cell(name) == shown

    text = table.build(view.BOTH, [(entry(name), rows((name, "rs", "5", 1)))], "all time")
    body = [row for row in lines(text) if row.startswith("| ") and "**" not in row and "---" not in row]

    # every body row of both tables still has exactly its own cells: an unescaped | would add one
    assert all(row.replace("\\|", "").count("|") in (4, 5) for row in body)


def test_a_long_item_table_is_cut_but_the_final_row_adds_everything():
    items = rows(*[(f"item{n:03d}", "rs", "1", 1) for n in range(table.MAX_ITEM_ROWS + 15)])

    text = table.item_table([(entry("Big"), items)])

    assert text.count("| item") == table.MAX_ITEM_ROWS
    assert f"**{table.MAX_ITEM_ROWS + 15} rs**" in text
    assert f"Showing the first {table.MAX_ITEM_ROWS} of {table.MAX_ITEM_ROWS + 15} items" in text


def test_nothing_in_a_table_is_a_float():
    parts = [(entry("L"), rows(("a", "rs", "0.1", 1), ("a", "rs", "0.2", 1)))]

    assert "| a | L | 0.3 rs | 2 |" in table.item_table(parts)  # Decimal: 0.1 + 0.2 is exactly 0.3
