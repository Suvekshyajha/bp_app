import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import type { ExpenseRecord, TrackerList } from "../../types";
import { KindsCard } from "./KindsCard";

const DEC = { year: 2026, month: 11 };
const list = (id: string, name: string, kind: TrackerList["kind"]): TrackerList => ({ id, name, kind, isDefault: false, count: 0, checklist: false });
const lists = (...data: TrackerList[]): Load<TrackerList[]> => ({ status: "ready", data });
const records = (items: ExpenseRecord[]): Load<RecordsWindow> => ({ status: "ready", data: { items, capped: false, from: "2026-10-03", to: "2026-12-31" } });
const rec = (listId: string, category: string, entryDate: string, amount = "1", unit = ""): ExpenseRecord => ({ id: category + entryDate + listId, amount, unit, category, entryDate, listId });

afterEach(cleanup);

describe("the habits, measures and reading card", () => {
  it("shows a quiet placeholder while loading", () => {
    render(<KindsCard lists={{ status: "loading" }} records={{ status: "loading" }} month={DEC} />);

    expect(screen.getByText("Loading…")).toBeTruthy();
  });

  it("says when it could not load", () => {
    render(<KindsCard lists={{ status: "error" }} records={records([])} month={DEC} />);

    expect(screen.getByRole("alert").textContent).toBe("Habits and measures could not be loaded.");
  });

  it("points to the Tracker page when there are no such lists", () => {
    render(<KindsCard lists={lists(list("m", "Expenses", "spending"))} records={records([])} month={DEC} />);

    expect(screen.getByText("No habit, measure or reading lists yet. Add one on the Tracker page.")).toBeTruthy();
  });

  it("shows each list with a heading and its sentences", () => {
    render(<KindsCard
      lists={lists(list("h", "Habits", "habit"), list("w", "Water", "total"))}
      records={records([rec("h", "read", "2026-12-01"), rec("h", "read", "2026-12-02"), rec("w", "water", "2026-12-01", "500", "ml")])}
      month={DEC}
    />);

    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);

    expect(headings).toEqual(["Habits", "Water"]);
    expect(screen.getByText("read: 2 days in December 2026 · best streak 2 days")).toBeTruthy();
    expect(screen.getByText("Total in December 2026: 500 ml")).toBeTruthy();
  });

  it("keeps the lists apart", () => {
    render(<KindsCard lists={lists(list("w", "Water", "total"), list("s", "Sleep", "average"))}
      records={records([rec("w", "water", "2026-12-01", "500", "ml")])} month={DEC} />);

    const sleep = screen.getByRole("heading", { name: "Sleep" }).parentElement as HTMLElement;

    expect(within(sleep).getByText("Nothing logged in December 2026.")).toBeTruthy();
  });

  it("still shows the lists when the records could not be read, with a warning", () => {
    render(<KindsCard lists={lists(list("h", "Habits", "habit"))} records={{ status: "error" }} month={DEC} />);

    expect(screen.getByRole("alert").textContent).toBe("Habits and measures could not be loaded.");
  });
});
