import { describe, expect, it } from "vitest";
import type { ExpenseRecord } from "../types";
import { categoryComparison, dailySpending, spendingUnits } from "./insightsSpending";

const DEC = { year: 2026, month: 11 };
const JAN = { year: 2027, month: 0 };
const SPENDING = new Set(["s1"]);

let n = 0;
const rec = (category: string, amount: string, entryDate: string, unit = "rs", listId = "s1"): ExpenseRecord => ({
  id: "r" + ++n, amount, unit, category, entryDate, listId,
});

const RECORDS = [
  rec("coffee", "60", "2026-12-05"), rec("coffee", "40", "2026-12-12"), rec("lunch", "250", "2026-12-05"),
  rec("coffee", "5", "2026-12-05", "usd"),
  rec("coffee", "80", "2026-11-20"), rec("taxi", "120", "2026-11-03"),
  rec("run", "5", "2026-12-05", "km", "w1"), // a workout: never spending
];

describe("spendingUnits", () => {
  it("lists the units used this month or last, from spending lists only", () => {
    expect(spendingUnits(RECORDS, SPENDING, DEC)).toEqual(["rs", "usd"]);
  });

  it("ignores a unit used only before last month, or only after the month", () => {
    const records = [rec("a", "1", "2026-09-30", "eur"), rec("b", "1", "2027-01-01", "gbp"), rec("c", "1", "2026-12-01", "rs")];

    expect(spendingUnits(records, SPENDING, DEC)).toEqual(["rs"]);
  });

  it("is empty when nothing was spent", () => {
    expect(spendingUnits([], SPENDING, DEC)).toEqual([]);
  });
});

describe("categoryComparison", () => {
  it("adds this month and last month per category, biggest this month first, for one unit", () => {
    expect(categoryComparison(RECORDS, SPENDING, DEC, "rs")).toEqual([
      { category: "lunch", current: "250", previous: "0", delta: "250" },
      { category: "coffee", current: "100", previous: "80", delta: "20" },
      { category: "taxi", current: "0", previous: "120", delta: "-120" },
    ]);
  });

  it("never mixes units", () => {
    expect(categoryComparison(RECORDS, SPENDING, DEC, "usd")).toEqual([
      { category: "coffee", current: "5", previous: "0", delta: "5" },
    ]);
  });

  it("is exact to the cent", () => {
    const records = [rec("tea", "0.1", "2026-12-01"), rec("tea", "0.2", "2026-12-02"), rec("tea", "0.1", "2026-11-01")];

    expect(categoryComparison(records, SPENDING, DEC, "rs")).toEqual([{ category: "tea", current: "0.3", previous: "0.1", delta: "0.2" }]);
  });

  it("counts the last day of the month and not the first day of the next", () => {
    const records = [rec("a", "7", "2026-12-31"), rec("a", "9", "2027-01-01")];

    expect(categoryComparison(records, SPENDING, DEC, "rs")).toEqual([{ category: "a", current: "7", previous: "0", delta: "7" }]);
  });

  it("takes December as the month before January, across the year", () => {
    const records = [rec("a", "7", "2026-12-31"), rec("a", "3", "2027-01-02")];

    expect(categoryComparison(records, SPENDING, JAN, "rs")).toEqual([{ category: "a", current: "3", previous: "7", delta: "-4" }]);
  });

  it("breaks a tie on this month by last month, then by name", () => {
    const records = [rec("b", "10", "2026-12-01"), rec("a", "10", "2026-12-01"), rec("c", "10", "2026-12-01"), rec("c", "5", "2026-11-01")];

    expect(categoryComparison(records, SPENDING, DEC, "rs").map((row) => row.category)).toEqual(["c", "a", "b"]);
  });

  it("counts only the lists it is given, so none given means nothing", () => {
    expect(categoryComparison([], SPENDING, DEC, "rs")).toEqual([]);
    expect(categoryComparison(RECORDS, new Set(["w1"]), DEC, "km")).toEqual([
      { category: "run", current: "5", previous: "0", delta: "5" },
    ]);
    expect(categoryComparison(RECORDS, new Set(), DEC, "rs")).toEqual([]);
  });

  it("treats a record with no unit as its own unit, shown as an empty string", () => {
    const records = [rec("misc", "9", "2026-12-01", "")];

    expect(spendingUnits(records, SPENDING, DEC)).toEqual([""]);
    expect(categoryComparison(records, SPENDING, DEC, "")).toEqual([{ category: "misc", current: "9", previous: "0", delta: "9" }]);
  });
});

describe("dailySpending", () => {
  it("has one point per day of the month, with the total and the running total", () => {
    const days = dailySpending(RECORDS, SPENDING, DEC, "rs");

    expect(days).toHaveLength(31);
    expect(days[0]).toEqual({ day: "2026-12-01", total: "0", cumulative: "0" });
    expect(days[4]).toEqual({ day: "2026-12-05", total: "310", cumulative: "310" }); // coffee 60 + lunch 250
    expect(days[11]).toEqual({ day: "2026-12-12", total: "40", cumulative: "350" });
    expect(days[30]).toEqual({ day: "2026-12-31", total: "0", cumulative: "350" });
  });

  it("knows how long February is, in a leap year and not", () => {
    expect(dailySpending([], SPENDING, { year: 2027, month: 1 }, "rs")).toHaveLength(28);
    expect(dailySpending([], SPENDING, { year: 2028, month: 1 }, "rs")).toHaveLength(29);
    expect(dailySpending([], SPENDING, { year: 2026, month: 3 }, "rs")).toHaveLength(30);
  });

  it("keeps units apart and ignores workouts and other months", () => {
    const days = dailySpending(RECORDS, SPENDING, DEC, "usd");

    expect(days[4].total).toBe("5");
    expect(days.at(-1)?.cumulative).toBe("5");
  });
});
