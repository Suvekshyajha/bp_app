import { describe, expect, it } from "vitest";
import { addAmounts, monthlyTotals, monthsBack, subtractAmounts } from "./expenseMonths";

const rec = (amount: string, entryDate: string, unit = "inr") => ({ id: entryDate + amount, amount, unit, category: "x", entryDate });

describe("addAmounts", () => {
  it("adds decimals exactly, with no floating-point drift", () => {
    expect(addAmounts(["0.1", "0.2"])).toBe("0.3");
    expect(addAmounts(["450", "300.5", "0.05"])).toBe("750.55");
    expect(addAmounts(["1200", "1"])).toBe("1201");
    expect(addAmounts([])).toBe("0");
  });

  it("keeps big sums exact", () => {
    expect(addAmounts(["999999999.99", "0.01"])).toBe("1000000000");
  });
});

describe("subtractAmounts", () => {
  it("subtracts exactly and keeps the sign", () => {
    expect(subtractAmounts("20", "80")).toBe("-60");
    expect(subtractAmounts("0.3", "0.1")).toBe("0.2");
    expect(subtractAmounts("1", "1.25")).toBe("-0.25");
    expect(subtractAmounts("5", "5")).toBe("0");
    expect(subtractAmounts("250", "0")).toBe("250");
  });
});

describe("monthlyTotals", () => {
  it("groups by month, newest first, one total per unit", () => {
    const rows = [
      rec("450", "2026-12-05"), rec("300.5", "2026-12-20"), rec("5", "2026-12-06", "km"),
      rec("60", "2026-11-30"),
    ];

    expect(monthlyTotals(rows)).toEqual([
      { month: "2026-12", totals: [{ unit: "inr", total: "750.5" }, { unit: "km", total: "5" }], count: 3 },
      { month: "2026-11", totals: [{ unit: "inr", total: "60" }], count: 1 },
    ]);
  });

  it("shows a record with no unit as an empty unit and sorts units by name", () => {
    expect(monthlyTotals([rec("5", "2026-12-01", ""), rec("2", "2026-12-02", "inr")])[0].totals).toEqual([
      { unit: "", total: "5" }, { unit: "inr", total: "2" },
    ]);
  });

  it("gives nothing for no records", () => {
    expect(monthlyTotals([])).toEqual([]);
  });
});

describe("monthsBack", () => {
  it("is the first day of the month the given number of months ago", () => {
    expect(monthsBack(new Date(2026, 11, 15), 11)).toBe("2026-01-01");
    expect(monthsBack(new Date(2026, 0, 31), 0)).toBe("2026-01-01");
    expect(monthsBack(new Date(2026, 1, 10), 3)).toBe("2025-11-01");
  });
});
