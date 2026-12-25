import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it } from "vitest";
import { periodOf, shortDay } from "../../services/insightsPeriod";
import { purchasesOf, spendingOf, withoutPrice } from "../../services/insightsSpending";
import type { ExpenseRecord, TrackerList } from "../../types";
import { NoPriceList, PurchaseList } from "./PurchaseList";

const DEC = periodOf({ year: 2026, month: 11 }, "2026-12-24");
const LISTS: TrackerList[] = ["s", "g"].map((id) => ({ id, name: id === "s" ? "Expenses" : "Groceries", kind: "spending", isDefault: id === "s", count: 0, checklist: false }));
const NAMES = new Map(LISTS.map((list) => [list.id, list.name]));
const rec = (id: string, category: string, amount: string, unit: string, day: string, listId = "s"): ExpenseRecord => ({ id, category, amount, unit, entryDate: day, listId });
const rows = (name: string) => within(screen.getByRole("list", { name })).getAllByRole("listitem").map((row) => row.textContent);

afterEach(cleanup);

it("lists what was bought in every currency with its day, list and price, the newest first", () => {
  const spending = spendingOf([
    rec("1", "lunch", "250", "Rs", "2026-12-03"), rec("2", "book", "20", "USD", "2026-12-07", "g"), rec("3", "rent", "9000", "Rs", "2026-11-05"),
  ], LISTS);
  render(<PurchaseList purchases={purchasesOf(spending, DEC)} listNames={NAMES} />);

  expect(rows("What you bought")).toEqual([`Book${shortDay("2026-12-07")}, Groceries20 USD`, `Lunch${shortDay("2026-12-03")}, Expenses250 Rs`]);
});

it("shows five purchases first and the rest on a click, and no list name when there is one list", () => {
  const spending = spendingOf(Array.from({ length: 7 }, (_, i) => rec("r" + i, "tea", "10", "Rs", "2026-12-02")), LISTS);
  render(<PurchaseList purchases={purchasesOf(spending, DEC)} listNames={new Map([["s", "Expenses"]])} />);
  expect(rows("What you bought")).toEqual(Array(5).fill(`Tea${shortDay("2026-12-02")}10 Rs`));

  fireEvent.click(screen.getByRole("button", { name: "Show all 7" }));
  expect(rows("What you bought")).toHaveLength(7);
});

it("says why something is not in the total, adds up packets but never bare numbers, and links to its list", () => {
  const spending = spendingOf([
    rec("1", "milk", "60", "packets", "2026-12-08"), rec("2", "milk", "2", "packets", "2026-12-09"), rec("3", "bus", "30", "", "2026-12-06"),
    rec("4", "bus", "20", "", "2026-12-05"), rec("5", "lunch", "250", "Rs", "2026-12-03"), rec("6", "milk", "9", "packets", "2026-11-09"), rec("7", "book", "20", "USD", "2026-12-03"),
  ], LISTS);
  render(<MemoryRouter><NoPriceList items={withoutPrice(spending, DEC)} href="/expenses?list=s" /></MemoryRouter>);

  expect(rows("Not in your total")).toEqual([
    "Milk2 days, no price saved62 packets", `Bus${shortDay("2026-12-06")}, no currency saved30`, `Bus${shortDay("2026-12-05")}, no currency saved20`,
  ]);
  expect(screen.getByRole("link", { name: "Add the price" }).getAttribute("href")).toBe("/expenses?list=s");
});
