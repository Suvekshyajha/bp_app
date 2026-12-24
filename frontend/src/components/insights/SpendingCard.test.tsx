import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { periodOf } from "../../services/insightsPeriod";
import { runningTotal, spendingSummary } from "../../services/insightsSpending";
import type { ExpenseRecord } from "../../types";
import { SpendingCard } from "./SpendingCard";
import { SpendingLine } from "./SpendingLine";

const DEC = { ...periodOf({ year: 2026, month: 11 }, "2026-12-24"), against: "by 24 Nov" };
let n = 0;
const rec = (category: string, amount: string, entryDate: string): ExpenseRecord => ({ id: "r" + ++n, amount, unit: "rs", category, entryDate, listId: "s1" });
const RECORDS = [rec("coffee", "60", "2026-12-05"), rec("coffee", "40", "2026-12-12"), rec("lunch", "300", "2026-12-05"), rec("coffee", "80", "2026-11-20"), rec("taxi", "120", "2026-11-03")];
const card = (records: ExpenseRecord[], notBought = "0") =>
  render(<SpendingCard summary={spendingSummary(records, DEC, "rs")} unit="rs" period={DEC} notBought={notBought} />);
const rows = () => within(screen.getByRole("list", { name: "Spending by category" })).getAllByRole("listitem");

afterEach(cleanup);

describe("where the money went", () => {
  it("shows each category with its amount, share and change, biggest first", () => {
    card(RECORDS);

    expect(rows().map((row) => row.textContent)).toEqual(["Lunch300 rs 75%nothing by 24 Nov", "Coffee100 rs 25%20 rs more than by 24 Nov"]);
    expect(screen.getByText(/Nothing this time on taxi \(120 rs by 24 Nov\)/)).toBeTruthy();
  });

  it("shows six categories first and the rest on a click", () => {
    card(Array.from({ length: 8 }, (_, i) => rec("c" + i, String(10 + i), "2026-12-02")));
    expect(rows()).toHaveLength(6);

    fireEvent.click(screen.getByRole("button", { name: "Show all 8 categories" }));
    expect(rows()).toHaveLength(8);
    expect(rows()[0].textContent).not.toMatch(/by 24 Nov/); // nothing at all the month before: no comparison
  });

  it("says when nothing was spent yet, and what is on a checklist but not ticked", () => {
    card([rec("taxi", "120", "2026-11-03")], "900");

    expect(screen.getByText("Nothing spent yet this month.")).toBeTruthy();
    expect(screen.getByText("Not counted: 900 rs on your checklists that is not ticked yet.")).toBeTruthy();
  });
});

describe("spending through the month", () => {
  const line = (records: ExpenseRecord[]) => render(
    <SpendingLine
      now={runningTotal(records, "rs", "2026-12-01", "2026-12-24")} before={runningTotal(records, "rs", "2026-11-01", "2026-11-30")}
      unit="rs" nowName="December 2026" beforeName="November 2026" perDay={400 / 24}
    />,
  );
  const plot = () => screen.getByRole("group", { name: /Spending through December 2026: 400 rs in all/ });

  it("reads a day with the arrow keys, starting at today, and has no number for a day to come", () => {
    line(RECORDS);

    fireEvent.keyDown(plot(), { key: "ArrowRight" });
    expect(screen.getByRole("status").textContent).toBe("Day 24December 2026: 400 rsNovember 2026: 200 rs");

    fireEvent.keyDown(plot(), { key: "ArrowRight" });
    expect(screen.getByRole("status").textContent).toBe("Day 25November 2026: 200 rs");
  });

  it("draws one line only when the month before has nothing", () => {
    line(RECORDS.slice(0, 3));

    expect(screen.queryByText("November 2026")).toBeNull();
  });

  it("gives the amount a day and the same numbers as a table", () => {
    line(RECORDS);

    expect(screen.getByText("That is about 17 rs a day.")).toBeTruthy();
    const body = within(screen.getByRole("table", { name: "Spending by day", hidden: true })).getAllByRole("row", { hidden: true }).slice(1);
    expect(body.map((row) => within(row).getAllByRole("cell", { hidden: true }).map((cell) => cell.textContent))).toEqual([["360 rs", "360 rs"], ["40 rs", "400 rs"]]);
  });
});
