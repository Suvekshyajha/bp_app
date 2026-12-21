import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import type { ExpenseRecord, JournalDay, TrackerList } from "../../types";
import { ActivityCard } from "./ActivityCard";

const DEC = { year: 2026, month: 11 };
const LISTS: Load<TrackerList[]> = {
  status: "ready",
  data: [
    { id: "s1", name: "Expenses", kind: "spending", isDefault: true, count: 0, checklist: false },
    { id: "w1", name: "Workouts", kind: "workout", isDefault: false, count: 0, checklist: false },
  ],
};
const rec = (id: string, entryDate: string, listId: string): ExpenseRecord => ({ id, amount: "5", unit: "km", category: "run", entryDate, listId });
const records = (items: ExpenseRecord[]): Load<RecordsWindow> => ({ status: "ready", data: { items, capped: false, from: "2026-10-03", to: "2026-12-31" } });
const journal = (days: JournalDay[]): Load<JournalDay[]> => ({ status: "ready", data: days });

const show = (r: Load<RecordsWindow>, d: Load<JournalDay[]>, l: Load<TrackerList[]> = LISTS) =>
  render(<ActivityCard lists={l} records={r} days={d} month={DEC} />);

afterEach(cleanup);

describe("the training and journaling card", () => {
  it("shows a quiet placeholder while everything loads", () => {
    show({ status: "loading" }, { status: "loading" });

    expect(screen.getByText("Loading…")).toBeTruthy();
  });

  it("has one cell per day, each labelled with what happened that day", () => {
    show(records([rec("a", "2026-12-05", "w1"), rec("b", "2026-12-09", "s1")]), journal([{ date: "2026-12-05", count: 1, mood: null }, { date: "2026-12-12", count: 2, mood: 4 }]));

    expect(screen.getAllByRole("listitem")).toHaveLength(31);
    expect(screen.getByLabelText("5 December: trained, wrote")).toBeTruthy();
    expect(screen.getByLabelText("12 December: wrote")).toBeTruthy();
    expect(screen.getByLabelText("9 December: nothing recorded")).toBeTruthy(); // a spending record is not training
    expect(screen.getByLabelText("1 December: nothing recorded")).toBeTruthy();
  });

  it("says in words how many days of each", () => {
    show(records([rec("a", "2026-12-05", "w1"), rec("b", "2026-12-06", "w1")]), journal([{ date: "2026-12-05", count: 1, mood: null }]));

    expect(screen.getByText("Trained on 2 days and wrote on 1 day.")).toBeTruthy();
  });

  it("says so when there is nothing in the month", () => {
    show(records([]), journal([]));

    expect(screen.getByText("No training or journaling recorded this month.")).toBeTruthy();
  });

  it("explains what the two marks mean", () => {
    show(records([]), journal([]));

    expect(screen.getByText("Trained")).toBeTruthy();
    expect(screen.getByText("Wrote")).toBeTruthy();
  });

  it("when the records fail, says so and still shows the days written", () => {
    show({ status: "error" }, journal([{ date: "2026-12-12", count: 1, mood: null }]));

    expect(screen.getByRole("alert").textContent).toBe("Training could not be loaded.");
    expect(screen.getByLabelText("12 December: wrote")).toBeTruthy();
  });

  it("when the journal fails, says so and still shows the training days", () => {
    show(records([rec("a", "2026-12-05", "w1")]), { status: "error" });

    expect(screen.getByRole("alert").textContent).toBe("Journal days could not be loaded.");
    expect(screen.getByLabelText("5 December: trained")).toBeTruthy();
  });

  it("when the lists fail, training cannot be told from spending, so it says so", () => {
    show(records([rec("a", "2026-12-05", "w1")]), journal([]), { status: "error" });

    expect(screen.getByRole("alert").textContent).toBe("Training could not be loaded.");
  });
});
