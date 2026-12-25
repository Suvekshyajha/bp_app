import { describe, expect, it } from "vitest";
import type { ExpenseRecord, TrackerList } from "../types";
import { isCurrency } from "./currencies";
import { periodOf } from "./insightsPeriod";
import { entriesOf, idleLists, roundTop, runningTotal, spendingOf, spendingSummary, spendingUnits, spentBetween } from "./insightsSpending";

const DEC = periodOf({ year: 2026, month: 11 }, "2026-12-24");
const NOV = periodOf({ year: 2026, month: 10 }, "2026-12-24");
const list = (id: string, kind: TrackerList["kind"], checklist = false): TrackerList => ({ id, name: id, kind, isDefault: false, count: 0, checklist });
const LISTS = [list("s1", "spending"), list("c1", "spending", true), list("w1", "workout")];

let n = 0;
const rec = (category: string, amount: string, entryDate: string, unit = "rs", listId = "s1", done?: boolean): ExpenseRecord => ({
  id: "r" + ++n, amount, unit, category, entryDate, listId, done,
});
const counted = (...records: ExpenseRecord[]) => spendingOf(records, LISTS).counted;

describe("spendingOf", () => {
  it("counts spending lists only", () => {
    expect(counted(rec("coffee", "60", "2026-12-05"), rec("run", "5", "2026-12-05", "km", "w1"), { ...rec("x", "1", "2026-12-05"), listId: undefined }).map((r) => r.category)).toEqual(["coffee"]);
  });

  it("counts a checklist item once it is ticked, and keeps the priced ones that are not apart", () => {
    const { counted, waiting } = spendingOf([
      rec("milk", "60", "2026-12-05", "rs", "c1", true), rec("rice", "900", "2026-12-05", "rs", "c1", false), rec("salt", "0", "2026-12-05", "rs", "c1", false),
      rec("lunch", "250", "2026-12-05", "rs", "s1", false), // not a checklist: always spent
    ], LISTS);

    expect(counted.map((r) => r.category)).toEqual(["milk", "lunch"]);
    expect(waiting.map((r) => r.category)).toEqual(["rice"]);
  });

  it("joins the spellings of one unit and one category under the most used one", () => {
    const records = counted(rec("Food", "1", "2026-12-01", "Rs"), rec("Food", "1", "2026-12-02", "Rs"), rec("food ", "1", "2026-12-03", "rs."), rec("food", "1", "2026-12-04", "USD"));

    expect(records.map((r) => [r.category, r.unit])).toEqual([["Food", "Rs"], ["Food", "Rs"], ["Food", "Rs"], ["Food", "USD"]]);
  });
});

describe("money and quantities", () => {
  it("keeps packets out of the money, and bare numbers when there are several currencies", () => {
    const found = spendingOf([rec("book", "9", "2026-12-04", "USD"), rec("lunch", "250", "2026-12-05", "Rs."), rec("milk", "62", "2026-12-08", "packets"), rec("tea", "2", "2026-12-08", "cup"), rec("bus", "30", "2026-12-08", "")], LISTS);

    expect(found.counted.map((r) => r.category)).toEqual(["book", "lunch"]);
    expect(found.assumed.size).toBe(0);
    expect(found.things.map((r) => r.category)).toEqual(["milk", "tea"]);
    expect(found.unnamed.map((r) => r.category)).toEqual(["bus"]);
  });

  it("counts a bare number in the only currency there is, and says which ones those were", () => {
    const bus = rec("bus", "30", "2026-12-08", "", "c1", true);
    const found = spendingOf([rec("lunch", "250", "2026-12-05", "Rs"), bus, rec("soap", "40", "2026-12-08", "", "c1", false), rec("milk", "2", "2026-12-08", "packets")], LISTS);

    expect(found.counted.map((r) => [r.category, r.unit])).toEqual([["lunch", "Rs"], ["bus", "Rs"]]);
    expect(found.waiting.map((r) => [r.category, r.unit])).toEqual([["soap", "Rs"]]);
    expect([[...found.assumed], found.unnamed, found.things.length]).toEqual([[bus.id], [], 1]);
  });

  it("names the spending lists that add nothing, with the reason", () => {
    const lists = [...LISTS, list("p1", "spending"), list("e1", "spending")];
    const records = [rec("lunch", "250", "2026-12-05"), rec("rice", "900", "2026-12-05", "rs", "c1", false), rec("milk", "2", "2026-12-05", "packets", "p1"), rec("old", "5", "2026-11-05", "rs", "e1")];

    expect(idleLists(records, lists, spendingOf(records, lists), DEC).map((l) => [l.id, l.why])).toEqual([
      ["c1", "1 not ticked yet"], ["p1", "no prices saved"], ["e1", "nothing saved in this month"],
    ]);
  });

  it("takes a bare number as money for someone who never names a currency", () => {
    const found = spendingOf([rec("bus", "30", "2026-12-08", ""), rec("milk", "62", "2026-12-08", "packets")], LISTS);

    expect([found.counted.map((r) => r.category), found.unnamed]).toEqual([["bus"], []]);
  });

  it("knows the usual ways to write a currency", () => {
    expect(["Rs", "rs.", "NPR", "₹", "रु", "usd", "$", "Rupees"].filter((unit) => !isCurrency(unit))).toEqual([]);
    expect(["packets", "kg", "km", "ml", "pen", "", " "].filter(isCurrency)).toEqual([]);
  });

  it("lists the entries of the period, the newest first", () => {
    const records = counted(rec("a", "1", "2026-12-02"), rec("b", "2", "2026-12-09"), rec("free", "0", "2026-12-09"), rec("old", "3", "2026-11-09"), rec("c", "4", "2026-12-03", "usd"));

    expect(entriesOf(records, "rs", DEC).map((r) => r.category)).toEqual(["b", "a"]);
  });
});

describe("spendingUnits", () => {
  it("lists the units of the period and the one before, the most used first", () => {
    const records = counted(rec("a", "1", "2026-11-28", "usd"), rec("a", "1", "2026-12-02", "rs"), rec("a", "1", "2026-12-03", "rs"), rec("a", "1", "2026-09-30", "eur"));

    expect(spendingUnits(records, DEC)).toEqual(["rs", "usd"]);
    expect(spendingUnits([], DEC)).toEqual([]);
  });
});

describe("spendingSummary", () => {
  const RECORDS = counted(
    rec("coffee", "60", "2026-12-05"), rec("coffee", "40", "2026-12-12"), rec("lunch", "300", "2026-12-24"), rec("coffee", "5", "2026-12-05", "usd"),
    rec("coffee", "80", "2026-11-20"), rec("taxi", "120", "2026-11-24"), rec("rent", "9000", "2026-11-25"), // after 24 November: not compared yet
    rec("later", "70", "2026-12-28"), // dated after today
  );

  it("compares the same days of both months, in one unit", () => {
    const summary = spendingSummary(RECORDS, DEC, "rs");

    expect(summary).toMatchObject({ total: "400", before: "200", delta: "200" });
    expect(summary.perDay).toBeCloseTo(400 / 24);
    expect(summary.rows).toEqual([
      { category: "lunch", current: "300", previous: "0", delta: "300", share: 75 },
      { category: "coffee", current: "100", previous: "80", delta: "20", share: 25 },
      { category: "taxi", current: "0", previous: "120", delta: "-120", share: 0 },
    ]);
  });

  it("counts a finished month whole", () => {
    expect(spendingSummary(RECORDS, NOV, "rs").total).toBe("9200");
  });

  it("is exact to the cent, and has no share of nothing", () => {
    const summary = spendingSummary(counted(rec("tea", "0.1", "2026-12-01"), rec("tea", "0.2", "2026-12-02")), DEC, "rs");

    expect(summary.total).toBe("0.3");
    expect(spendingSummary(counted(rec("tea", "5", "2026-11-01")), DEC, "rs").rows[0].share).toBe(0);
  });
});

describe("runningTotal and spentBetween", () => {
  const RECORDS = counted(rec("a", "60", "2026-12-02"), rec("b", "40", "2026-12-04"), rec("c", "9", "2026-12-03", "usd"), rec("d", "7", "2026-12-28"));

  it("has one point per day up to the last day asked for, and stops there", () => {
    expect(runningTotal(RECORDS, "rs", "2026-12-01", "2026-12-05").map((point) => [point.total, point.cumulative])).toEqual([
      ["0", "0"], ["60", "60"], ["0", "60"], ["40", "100"], ["0", "100"],
    ]);
  });

  it("adds what lies between two days", () => {
    expect(spentBetween(RECORDS, "rs", "2026-12-01", "2026-12-24")).toBe("100");
  });
});

describe("roundTop", () => {
  it("gives a round number at or above the highest value", () => {
    expect([0, 7, 950, 1000, 24330, 61000].map(roundTop)).toEqual([1, 8, 1000, 1000, 30000, 80000]);
  });
});
