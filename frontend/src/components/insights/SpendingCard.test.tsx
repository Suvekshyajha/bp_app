import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { periodOf, shortDay } from "../../services/insightsPeriod";
import { runningTotal } from "../../services/insightsSpending";
import type { ExpenseRecord } from "../../types";
import { SpendingCard } from "./SpendingCard";
import { SpendingLine } from "./SpendingLine";

const DEC = { ...periodOf({ year: 2026, month: 11 }, "2026-12-24"), against: "the same days in November" };
let n = 0;
const rec = (category: string, amount: string, entryDate: string): ExpenseRecord => ({ id: "r" + ++n, amount, unit: "rs", category, entryDate, listId: "s1" });
const RECORDS = [rec("coffee", "60", "2026-12-05"), rec("coffee", "40", "2026-12-12"), rec("lunch", "300", "2026-12-05"), rec("coffee", "80", "2026-11-20"), rec("taxi", "120", "2026-11-03")];
const card = (records: ExpenseRecord[]) => render(
  <SpendingCard records={records} unit="rs" period={DEC} types={{ status: "error" }} listNames={new Map([["s1", "Expenses"]])} chosen={null} onChoose={() => {}} />,
);
const rows = () => within(screen.getByRole("list", { name: "Spending by item" })).getAllByRole("listitem");

afterEach(cleanup);

describe("where the money went", () => {
  it("shows each category with its amount and share, biggest first", () => {
    card(RECORDS);

    expect(rows().map((row) => row.textContent)).toEqual(["Lunch300 Rs 75%", "Coffee100 Rs 25%20 Rs more than the same days in November"]);
  });

  it("opens a category to the entries behind it, one at a time, and closes it again", () => {
    card(RECORDS);
    const coffee = screen.getByRole("button", { name: /^Coffee/ });
    expect(coffee.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(coffee);
    const entries = within(screen.getByRole("list", { name: "Coffee: entries" })).getAllByRole("listitem");
    expect(entries.map((entry) => entry.textContent)).toEqual([shortDay("2026-12-12") + "40 Rs", shortDay("2026-12-05") + "60 Rs"]); // not November's

    fireEvent.click(screen.getByRole("button", { name: /^Lunch/ }));
    expect(screen.queryByRole("list", { name: "Coffee: entries" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^Lunch/ }));
    expect(screen.queryByRole("list", { name: "Lunch: entries" })).toBeNull();
  });

  it("shows six categories first and the rest on a click", () => {
    card(Array.from({ length: 8 }, (_, i) => rec("c" + i, String(10 + i), "2026-12-02")));
    expect(rows()).toHaveLength(6);

    fireEvent.click(screen.getByRole("button", { name: "Show all 8 items" }));
    expect(rows()).toHaveLength(8);
  });
});

describe("spending through the month", () => {
  const line = (records: ExpenseRecord[]) => render(
    <SpendingLine
      now={runningTotal(records, "rs", "2026-12-01", "2026-12-24")} before={runningTotal(records, "rs", "2026-11-01", "2026-11-30")}
      unit="rs" nowName="December 2026" beforeName="November 2026" perDay={400 / 24}
    />,
  );
  const plot = () => screen.getByRole("group", { name: /Spending through December 2026: 400 Rs in all/ });

  it("reads a day with the arrow keys, starting at today, and has no number for a day to come", () => {
    line(RECORDS);

    fireEvent.keyDown(plot(), { key: "ArrowRight" });
    expect(screen.getByRole("status").textContent).toBe("Day 24December 2026: 400 RsNovember 2026: 200 Rs");

    fireEvent.keyDown(plot(), { key: "ArrowRight" });
    expect(screen.getByRole("status").textContent).toBe("Day 25November 2026: 200 Rs");
  });

  it("draws one line only when the month before has nothing", () => {
    line(RECORDS.slice(0, 3));

    expect(screen.queryByText("November 2026")).toBeNull();
  });

  it("gives the amount a day and the same numbers as a table", () => {
    line(RECORDS);

    expect(screen.getByText("That is about 17 Rs a day.")).toBeTruthy();
    const body = within(screen.getByRole("table", { name: "Spending by day", hidden: true })).getAllByRole("row", { hidden: true }).slice(1);
    expect(body.map((row) => within(row).getAllByRole("cell", { hidden: true }).map((cell) => cell.textContent))).toEqual([["360 Rs", "360 Rs"], ["40 Rs", "400 Rs"]]);
  });
});
