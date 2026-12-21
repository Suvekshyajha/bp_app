import { describe, expect, it } from "vitest";
import type { ExpenseRecord, TrackerList } from "../types";
import { kindsSummary } from "./insightsKinds";

const DEC = { year: 2026, month: 11 };
const list = (id: string, name: string, kind: TrackerList["kind"]): TrackerList => ({ id, name, kind, isDefault: false, count: 0, checklist: false });
let n = 0;
const rec = (listId: string, category: string, entryDate: string, amount = "1", unit = ""): ExpenseRecord => ({ id: "r" + ++n, amount, unit, category, entryDate, listId });

const HABITS = list("h", "Habits", "habit");
const WATER = list("w", "Water", "total");
const SLEEP = list("s", "Sleep", "average");
const BOOKS = list("b", "Books", "reading");
const MONEY = list("m", "Expenses", "spending");

describe("kindsSummary", () => {
  it("has nothing for lists of the older kinds, or no lists", () => {
    expect(kindsSummary([MONEY], [rec("m", "lunch", "2026-12-02", "450", "rs")], DEC)).toEqual([]);
    expect(kindsSummary([], [], DEC)).toEqual([]);
  });

  it("counts the days a habit was done in the month, once per day, and its best streak", () => {
    const records = [
      rec("h", "meditate", "2026-12-01"), rec("h", "meditate", "2026-12-02"), rec("h", "meditate", "2026-12-03"),
      rec("h", "meditate", "2026-12-03"), rec("h", "meditate", "2026-12-10"), rec("h", "read", "2026-12-05"),
      rec("h", "meditate", "2026-11-28"),
    ];

    const [row] = kindsSummary([HABITS], records, DEC);

    expect(row).toMatchObject({ listId: "h", name: "Habits", kind: "habit" });
    expect(row.lines).toEqual([
      "meditate: 4 days in December 2026 · best streak 3 days",
      "read: 1 day in December 2026 · best streak 1 day",
    ]);
  });

  it("lets a streak run over the month start", () => {
    const records = ["2026-11-29", "2026-11-30", "2026-12-01"].map((d) => rec("h", "read", d));

    expect(kindsSummary([HABITS], records, DEC)[0].lines).toEqual(["read: 1 day in December 2026 · best streak 3 days"]);
  });

  it("totals a measure for the month, one line per unit, exactly", () => {
    const records = [rec("w", "water", "2026-12-01", "500.5", "ml"), rec("w", "water", "2026-12-02", "250.25", "ml"), rec("w", "water", "2026-12-03", "2", "litre"), rec("w", "water", "2026-11-30", "999", "ml")];

    expect(kindsSummary([WATER], records, DEC)[0].lines).toEqual([
      "Total in December 2026: 2 litre",
      "Total in December 2026: 750.75 ml",
    ]);
  });

  it("averages a measure over the days logged, a day being the sum of its records", () => {
    const records = [rec("s", "sleep", "2026-12-01", "7", "hours"), rec("s", "sleep", "2026-12-02", "8", "hours"), rec("s", "sleep", "2026-12-02", "0.5", "hours")];

    expect(kindsSummary([SLEEP], records, DEC)[0].lines).toEqual(["Average a day in December 2026: 7.75 hours"]);
  });

  it("counts the books finished in the month and names the newest three", () => {
    const records = ["dune", "emma", "ulysses", "persuasion"].map((t, i) => rec("b", t, `2026-12-0${i + 1}`, "1", "book"));
    records.push(rec("b", "old", "2026-11-30", "1", "book"));

    expect(kindsSummary([BOOKS], records, DEC)[0].lines).toEqual(["4 books finished in December 2026: persuasion, ulysses, emma"]);
  });

  it("says when nothing was logged in the month", () => {
    const rows = kindsSummary([HABITS, WATER, BOOKS], [rec("h", "read", "2026-11-05")], DEC);

    expect(rows.map((r) => r.lines)).toEqual([["Nothing logged in December 2026."], ["Nothing logged in December 2026."], ["Nothing logged in December 2026."]]);
  });

  it("keeps each list to its own records", () => {
    const records = [rec("w", "water", "2026-12-01", "500", "ml"), rec("s", "sleep", "2026-12-01", "7", "hours")];

    const rows = kindsSummary([WATER, SLEEP], records, DEC);

    expect(rows.map((r) => r.lines)).toEqual([["Total in December 2026: 500 ml"], ["Average a day in December 2026: 7 hours"]]);
  });
});
