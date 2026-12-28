import { expect, it } from "vitest";
import type { ExpenseRecord, JournalDay } from "../types";
import { lastWeek, weekLines } from "./insightsWeek";

const rec = (category: string, amount: string, entryDate: string, unit = "Rs"): ExpenseRecord => ({ id: category + entryDate, category, amount, unit, entryDate });
const day = (date: string, mood: number | null = null): JournalDay => ({ date, count: 1, mood });
const week = lastWeek("2026-12-24"); // a Thursday: 14 to 20 December against 7 to 13

it("is the last week that is over, also across a new year and on its own first and last day", () => {
  expect([week.from, week.to, week.beforeFrom, week.beforeTo]).toEqual(["2026-12-14", "2026-12-20", "2026-12-07", "2026-12-13"]);
  expect(lastWeek("2026-12-20").to).toBe("2026-12-13"); // Sunday: this week is not over yet
  expect(lastWeek("2026-12-21").to).toBe("2026-12-20"); // Monday
  expect(lastWeek("2027-01-05")).toMatchObject({ from: "2026-12-28", to: "2027-01-03" });
});

it("compares money, days and mood with the week before; this week counts nowhere", () => {
  const lines = weekLines(
    week,
    [rec("Food", "300", "2026-12-14"), rec("Bus", "50.50", "2026-12-20"), rec("Food", "400", "2026-12-13"), rec("Rent", "9000", "2026-12-21"), rec("Old", "7", "2026-12-06")],
    new Set(["2026-12-15", "2026-12-16", "2026-12-08", "2026-12-22"]),
    [day("2026-12-14", 4), day("2026-12-15", 4), day("2026-12-16", 5), day("2026-12-07", 3), day("2026-12-08", 3), day("2026-12-09", 3)],
  );

  expect(lines).toEqual([
    { id: "spent:Rs", label: "Spent", value: "350.5 Rs", notes: ["49.5 Rs less than the week before", "Most on Food: 300 Rs"] },
    { id: "trained", label: "Trained", value: "2 days", notes: ["1 more than the week before"] },
    { id: "wrote", label: "Wrote", value: "3 days", notes: ["No change from the week before"] },
    { id: "mood", label: "Mood", value: "4.3 of 5", notes: ["Good", "Better than the week before"] },
  ]);
});

it("never adds currencies together, and says when one of them has nothing", () => {
  const lines = weekLines(week, [rec("Food", "300", "2026-12-14"), rec("Food", "20", "2026-12-08", "USD")], null, null);

  expect(lines.map((line) => line.value)).toEqual(["300 Rs", "Nothing in USD"]);
  expect(lines[1].notes).toEqual(["20 USD less than the week before"]);
});

it("needs three days with a mood, and has no line for what is empty or was not loaded", () => {
  expect(weekLines(week, [], new Set(), [day("2026-12-14", 4), day("2026-12-15", 4)]).map((line) => line.id)).toEqual(["wrote"]);
  expect(weekLines(week, null, null, null)).toEqual([]);
  expect(weekLines(week, [rec("Rent", "9000", "2026-12-21")], new Set(), [])).toEqual([]);
});
