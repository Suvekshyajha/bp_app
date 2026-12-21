import { describe, expect, it } from "vitest";
import type { ExpenseRecord } from "../types";
import { habitSummary, measureSummary, readingSummary } from "./listKinds";

let n = 0;
const rec = (category: string, entryDate: string, amount = "1", unit = ""): ExpenseRecord => ({ id: "r" + ++n, amount, unit, category, entryDate });

describe("habitSummary", () => {
  it("is empty with no records", () => {
    expect(habitSummary([], "2026-12-21")).toEqual([]);
  });

  it("counts a streak that ends today", () => {
    const records = ["2026-12-19", "2026-12-20", "2026-12-21"].map((d) => rec("meditate", d));

    expect(habitSummary(records, "2026-12-21")).toEqual([{ name: "meditate", current: 3, best: 3, doneThisMonth: 3, doneToday: true }]);
  });

  it("keeps a streak alive when today is not done yet but yesterday was", () => {
    const records = ["2026-12-19", "2026-12-20"].map((d) => rec("meditate", d));

    expect(habitSummary(records, "2026-12-21")[0]).toMatchObject({ current: 2, doneToday: false });
  });

  it("is 0 once a whole day was missed, and best remembers the old run", () => {
    const records = ["2026-12-10", "2026-12-11", "2026-12-12", "2026-12-14"].map((d) => rec("meditate", d));

    expect(habitSummary(records, "2026-12-16")[0]).toMatchObject({ current: 0, best: 3 });
  });

  it("runs across a month end and a year end", () => {
    const records = ["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02"].map((d) => rec("read", d));

    expect(habitSummary(records, "2027-01-02")[0]).toMatchObject({ current: 4, best: 4, doneThisMonth: 2 });
  });

  it("runs across 29 February in a leap year and not in another year", () => {
    const leap = ["2028-02-28", "2028-02-29", "2028-03-01"].map((d) => rec("read", d));
    const plain = ["2027-02-28", "2027-03-01"].map((d) => rec("read", d));

    expect(habitSummary(leap, "2028-03-01")[0].current).toBe(3);
    expect(habitSummary(plain, "2027-03-01")[0].current).toBe(2);
  });

  it("counts a day once when it has two records", () => {
    const records = [rec("meditate", "2026-12-21"), rec("meditate", "2026-12-21")];

    expect(habitSummary(records, "2026-12-21")[0]).toMatchObject({ current: 1, best: 1, doneThisMonth: 1 });
  });

  it("keeps habits apart, sorted by name, and ignores the case of the name", () => {
    const records = [rec("Read", "2026-12-21"), rec("meditate", "2026-12-21"), rec("read", "2026-12-20")];

    const rows = habitSummary(records, "2026-12-21");

    expect(rows.map((r) => [r.name, r.current])).toEqual([["meditate", 1], ["read", 2]]);
  });

  it("does not count a future day as today's streak", () => {
    expect(habitSummary([rec("meditate", "2026-12-25")], "2026-12-21")[0]).toMatchObject({ current: 0, doneToday: false });
  });
});

describe("measureSummary", () => {
  // 2026-12-21 is a Monday: this week is 21 to 27 December, last week 14 to 20
  const water = (d: string, amount: string, unit = "ml") => rec("water", d, amount, unit);

  it("is empty with no records", () => {
    expect(measureSummary([], "total", "2026-12-21")).toEqual([]);
  });

  it("adds up the day, this week and last week, exactly", () => {
    const records = [water("2026-12-21", "500.5"), water("2026-12-21", "250.25"), water("2026-12-19", "300"), water("2026-12-14", "100.1"), water("2026-12-13", "999")];

    const [ml] = measureSummary(records, "total", "2026-12-21");

    expect(ml.unit).toBe("ml");
    expect(ml.perDay.find((d) => d.day === "2026-12-21")?.value).toBe("750.75");
    expect(ml.thisWeek).toBe("750.75");
    expect(ml.lastWeek).toBe("400.1");
  });

  it("never adds two units together", () => {
    const records = [water("2026-12-21", "500", "ml"), water("2026-12-21", "2", "litre")];

    const rows = measureSummary(records, "total", "2026-12-21");

    expect(rows.map((r) => [r.unit, r.thisWeek])).toEqual([["litre", "2"], ["ml", "500"]]);
  });

  it("treats units as the same ignoring case", () => {
    const rows = measureSummary([water("2026-12-21", "1", "ML"), water("2026-12-22", "2", "ml")], "total", "2026-12-22");

    expect(rows).toHaveLength(1);
    expect(rows[0].thisWeek).toBe("3");
  });

  it("averages over the days that have a record, not over all days", () => {
    const sleep = (d: string, a: string) => rec("sleep", d, a, "hours");
    const records = [sleep("2026-12-21", "7"), sleep("2026-12-23", "8"), sleep("2026-12-15", "6.5")];

    const [hours] = measureSummary(records, "average", "2026-12-23");

    expect(hours.thisWeek).toBe("7.5");
    expect(hours.lastWeek).toBe("6.5");
  });

  it("rounds an average to 2 decimals, half up, without float error", () => {
    const sleep = (d: string, a: string) => rec("sleep", d, a, "hours");

    expect(measureSummary([sleep("2026-12-21", "7"), sleep("2026-12-22", "7"), sleep("2026-12-23", "8")], "average", "2026-12-23")[0].thisWeek).toBe("7.33");
    expect(measureSummary([sleep("2026-12-21", "0.005")], "average", "2026-12-21")[0].thisWeek).toBe("0.01");
  });

  it("says a week with no records is nothing, not zero", () => {
    const [ml] = measureSummary([water("2026-12-10", "500")], "total", "2026-12-21");

    expect(ml.thisWeek).toBeNull();
    expect(ml.lastWeek).toBeNull();
  });

  it("lists the last 14 days, today included, oldest first, and only days that have a record", () => {
    const [ml] = measureSummary([water("2026-12-21", "1"), water("2026-12-09", "2"), water("2026-12-08", "3")], "total", "2026-12-21");

    expect(ml.perDay.map((d) => d.day)).toEqual(["2026-12-08", "2026-12-09", "2026-12-21"]);
    expect(measureSummary([water("2026-12-07", "3")], "total", "2026-12-21")[0].perDay).toEqual([]);
  });
});

describe("readingSummary", () => {
  const book = (title: string, d: string) => rec(title, d, "1", "book");

  it("is empty with no books", () => {
    expect(readingSummary([], "2026-12-21")).toEqual({ thisYear: 0, thisMonth: 0, titles: [] });
  });

  it("counts books this year and this month and lists the newest first", () => {
    const books = [book("dune", "2026-12-02"), book("emma", "2026-03-10"), book("ulysses", "2025-12-30"), book("persuasion", "2026-12-20")];

    const summary = readingSummary(books, "2026-12-21");

    expect(summary.thisYear).toBe(3);
    expect(summary.thisMonth).toBe(2);
    expect(summary.titles.map((t) => t.title)).toEqual(["persuasion", "dune", "emma", "ulysses"]);
  });

  it("counts a book read twice twice", () => {
    expect(readingSummary([book("dune", "2026-03-01"), book("dune", "2026-11-01")], "2026-12-21").thisYear).toBe(2);
  });

  it("puts books on the same day in a steady order", () => {
    const a = book("aaa", "2026-12-02");
    const b = book("bbb", "2026-12-02");

    expect(readingSummary([a, b], "2026-12-21").titles.map((t) => t.title)).toEqual(["aaa", "bbb"]);
    expect(readingSummary([b, a], "2026-12-21").titles.map((t) => t.title)).toEqual(["aaa", "bbb"]);
  });
});
