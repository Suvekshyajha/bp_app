import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Load, RecordsWindow } from "../../pages/useInsightsData";
import type { ExpenseRecord, TrackerList } from "../../types";
import { SpendingCard } from "./SpendingCard";

const DEC = { year: 2026, month: 11 };
const LISTS: Load<TrackerList[]> = {
  status: "ready",
  data: [
    { id: "s1", name: "Expenses", kind: "spending", isDefault: true, count: 0, checklist: false },
    { id: "w1", name: "Workouts", kind: "workout", isDefault: false, count: 0, checklist: false },
  ],
};

let n = 0;
const rec = (category: string, amount: string, entryDate: string, unit = "rs", listId = "s1"): ExpenseRecord => ({
  id: "r" + ++n, amount, unit, category, entryDate, listId,
});
const window = (items: ExpenseRecord[], capped = false): Load<RecordsWindow> => ({
  status: "ready", data: { items, capped, from: "2026-10-03", to: "2026-12-31" },
});

const RECORDS = [
  rec("coffee", "60", "2026-12-05"), rec("coffee", "40", "2026-12-12"), rec("lunch", "250", "2026-12-05"),
  rec("coffee", "5", "2026-12-05", "usd"),
  rec("coffee", "80", "2026-11-20"), rec("taxi", "120", "2026-11-03"),
  rec("run", "5", "2026-12-05", "km", "w1"),
];

const show = (records: Load<RecordsWindow>, lists: Load<TrackerList[]> = LISTS) =>
  render(<SpendingCard lists={lists} records={records} month={DEC} />);
const rows = () => within(screen.getByRole("list", { name: "Spending by category" })).getAllByRole("listitem");

afterEach(cleanup);

describe("the spending card", () => {
  it("shows a quiet placeholder while loading", () => {
    show({ status: "loading" });

    expect(screen.getByText("Loading spending…")).toBeTruthy();
  });

  it("says it could not load, whichever source failed", () => {
    show({ status: "error" });
    expect(screen.getByRole("alert").textContent).toBe("Spending could not be loaded.");

    cleanup();
    show(window(RECORDS), { status: "error" });
    expect(screen.getByRole("alert").textContent).toBe("Spending could not be loaded.");
  });

  it("shows each category with this month, last month and the change, biggest this month first", () => {
    show(window(RECORDS));

    expect(rows().map((row) => row.textContent)).toEqual([
      expect.stringMatching(/^lunch.*250 rs.*0 rs.*\+250 rs$/),
      expect.stringMatching(/^coffee.*100 rs.*80 rs.*\+20 rs$/),
      expect.stringMatching(/^taxi.*0 rs.*120 rs.*−120 rs$/),
    ]);
  });

  it("never shows a workout as spending", () => {
    show(window(RECORDS));

    expect(screen.queryByText("run")).toBeNull();
    expect(screen.queryByText(/km/)).toBeNull();
  });

  it("shows one unit at a time with a switch, and never adds units together", () => {
    show(window(RECORDS));
    expect(screen.getByRole("button", { name: "rs" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "usd" }));

    expect(rows().map((row) => row.textContent)).toEqual([expect.stringMatching(/^coffee.*5 usd/)]);
    expect(screen.queryByText(/250 rs/)).toBeNull();
  });

  it("says so in words when nothing was spent this month or last", () => {
    show(window([]));

    expect(screen.getByText("No spending recorded for December 2026 or November 2026.")).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Spending by category" })).toBeNull();
  });

  it("says nothing was spent yet this month when only last month has records", () => {
    show(window([rec("taxi", "120", "2026-11-03")]));

    expect(screen.getByText("Nothing spent in December 2026 yet.")).toBeTruthy();
    expect(rows()).toHaveLength(1);
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("says only the newest records were read when the window was capped", () => {
    show(window(RECORDS, true));

    expect(screen.getByText("Only the newest 1000 records were read, so older months may be missing.")).toBeTruthy();
  });

  it("does not show the capped note when everything was read", () => {
    show(window(RECORDS, false));

    expect(screen.queryByText(/Only the newest/)).toBeNull();
  });

  it("draws the day-by-day line with a text version of the same numbers", () => {
    show(window(RECORDS));

    expect(screen.getByRole("img", { name: /Spending day by day in December 2026: 350 rs in total/ })).toBeTruthy();

    const table = screen.getByRole("table", { name: "Spending by day, text version" });
    const body = within(table).getAllByRole("row").slice(1);

    expect(body.map((row) => row.textContent)).toEqual(["5 Dec310 rs310 rs", "12 Dec40 rs350 rs"]);
  });

  it("says what the line is and where it starts and ends", () => {
    show(window(RECORDS));

    expect(screen.getByText("Running total, day by day")).toBeTruthy();
    expect(screen.getByText("1 Dec")).toBeTruthy();
    expect(screen.getByText("31 Dec")).toBeTruthy();
  });

  it("totals this month and last month in the unit shown", () => {
    show(window(RECORDS));

    expect(screen.getByText(/December 2026: 350 rs/)).toBeTruthy();
    expect(screen.getByText(/November 2026: 200 rs/)).toBeTruthy();
  });
});
