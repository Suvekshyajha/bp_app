import { describe, expect, it } from "vitest";
import type { ExpenseRecord, TrackerList } from "../types";
import { kindsSummary, thingTiles } from "./insightsKinds";
import { periodOf } from "./insightsPeriod";

const DEC = periodOf({ year: 2026, month: 11 }, "2026-12-24");
const list = (id: string, name: string, kind: TrackerList["kind"]): TrackerList => ({ id, name, kind, isDefault: false, count: 0, checklist: false });
let n = 0;
const rec = (listId: string, category: string, entryDate: string, amount = "1", unit = ""): ExpenseRecord => ({ id: "r" + ++n, amount, unit, category, entryDate, listId });

const HABITS = list("h", "Habits", "habit");
const WATER = list("w", "Water", "total");
const SLEEP = list("s", "Sleep", "average");
const BOOKS = list("b", "Books", "reading");
const tiles = (entry: TrackerList, records: ExpenseRecord[]) => kindsSummary([entry], records, DEC)[0].tiles;

describe("kindsSummary", () => {
  it("has nothing for spending lists, or no lists", () => {
    expect(kindsSummary([list("m", "Expenses", "spending")], [rec("m", "lunch", "2026-12-02", "450", "rs")], DEC)).toEqual([]);
    expect(kindsSummary([], [], DEC)).toEqual([]);
  });

  it("counts the days a habit was done, once per day, out of the days so far", () => {
    const records = ["01", "02", "03", "03", "10"].map((d) => rec("h", "meditate", "2026-12-" + d));

    expect(tiles(HABITS, [...records, rec("h", "read", "2026-12-05"), rec("h", "read", "2026-12-30")])).toEqual([
      { title: "meditate", value: "4 of 24 days", note: "longest run 3 days" },
      { title: "read", value: "1 of 24 days", note: "longest run 1 day" },
    ]);
  });

  it("lets a run go over the start of the month", () => {
    expect(tiles(HABITS, ["2026-11-29", "2026-11-30", "2026-12-01"].map((d) => rec("h", "read", d)))[0].note).toBe("longest run 3 days");
  });

  it("totals a measure exactly, one tile per unit whatever its capitals", () => {
    const records = [rec("w", "water", "2026-12-01", "500.5", "ml"), rec("w", "water", "2026-12-02", "250.5", "ML"), rec("w", "water", "2026-12-03", "2", "litre"), rec("w", "water", "2026-11-30", "999", "ml")];

    expect(tiles(WATER, records)).toEqual([
      { title: "in total", value: "2 litre", note: "logged on 1 day" },
      { title: "in total", value: "751 ml", note: "about 375.5 ml on each of 2 days logged" },
    ]);
  });

  it("averages a measure over the days logged, a day being the sum of its records", () => {
    const records = [rec("s", "sleep", "2026-12-01", "7", "hours"), rec("s", "sleep", "2026-12-02", "8", "hours"), rec("s", "sleep", "2026-12-02", "0.5", "hours")];

    expect(tiles(SLEEP, records)).toEqual([{ title: "on average", value: "7.75 hours", note: "a day, over 2 days logged" }]);
  });

  it("counts the books finished and names the newest three", () => {
    const records = ["dune", "emma", "ulysses", "persuasion"].map((t, i) => rec("b", t, `2026-12-0${i + 1}`, "1", "book"));

    expect(tiles(BOOKS, [...records, rec("b", "old", "2026-11-30", "1", "book")])).toEqual([
      { title: "finished", value: "4 books", note: "persuasion, ulysses, emma and 1 more" },
    ]);
  });

  it("keeps each list to its own records, with no tiles for a list without any", () => {
    const rows = kindsSummary([WATER, SLEEP], [rec("w", "water", "2026-12-01", "500", "ml"), rec("s", "sleep", "2026-11-01", "7", "hours")], DEC);

    expect(rows.map((row) => [row.name, row.tiles.length])).toEqual([["Water", 1], ["Sleep", 0]]);
  });
});

it("adds up quantities from spending lists per thing and unit, the most regular first", () => {
  const period = periodOf({ year: 2026, month: 11 }, "2026-12-24");
  const thing = (id: string, category: string, amount: string, unit: string, entryDate: string) => ({ id, category, amount, unit, entryDate, listId: "s" });

  expect(thingTiles([
    thing("1", "eggs", "12", "pieces", "2026-12-02"), thing("2", "milk", "60", "packets", "2026-12-08"), thing("3", "milk", "2", "packets", "2026-12-09"), thing("4", "milk", "9", "packets", "2026-11-09"),
  ], period)).toEqual([
    { title: "milk", value: "62 packets", note: "on 2 days" }, { title: "eggs", value: "12 pieces", note: "on 1 day" },
  ]);
});
