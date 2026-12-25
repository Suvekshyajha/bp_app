import { describe, expect, it } from "vitest";
import { periodOf } from "./insightsPeriod";
import type { SpendingSummary } from "./insightsSpending";
import { changeText, daysChange, daysHeadline, moodSentence, spentHeadline } from "./insightsSummary";

const DEC = { ...periodOf({ year: 2026, month: 11 }, "2026-12-24"), against: "the same days in November" }; // the date format is the reader's own
const NOV = { ...periodOf({ year: 2026, month: 10 }, "2026-12-24"), against: "October" };
const summary = (total: string, before: string): SpendingSummary => ({ total, before, delta: String(Number(total) - Number(before)), perDay: 0, rows: [] });

describe("the sentence that starts a section", () => {
  it("says what was spent", () => {
    expect(spentHeadline(summary("4200", "5100"), "rs", DEC, "December")).toBe("You spent 4,200 Rs in December.");
    expect(spentHeadline(summary("50", "0"), "", DEC, "December")).toBe("You spent 50 in December.");
    expect(spentHeadline(summary("0", "80"), "Rs", DEC, "December")).toBe("Nothing spent in December yet.");
    expect(spentHeadline(summary("0", "80"), "Rs", NOV, "November")).toBe("Nothing spent in November.");
  });

  it("counts days", () => {
    expect(daysHeadline("trained", { now: 8, before: 6 }, DEC, "December")).toBe("You trained on 8 days in December.");
    expect(daysHeadline("wrote", { now: 1, before: 3 }, DEC, "December")).toBe("You wrote on 1 day in December.");
    expect(daysHeadline("trained", { now: 0, before: 3 }, DEC, "December")).toBe("No training in December yet.");
  });

  it("compares amounts and days, and days only with something", () => {
    expect(changeText("-900", "Rs", DEC.against)).toBe("900 Rs less than the same days in November");
    expect(changeText("0", "Rs", NOV.against)).toBe("no change from October");
    expect(daysChange({ now: 8, before: 6 }, DEC)).toBe("2 more than the same days in November");
    expect(daysChange({ now: 1, before: 3 }, NOV)).toBe("2 fewer than October");
    expect(daysChange({ now: 3, before: 3 }, NOV)).toBe("no change from October");
    expect(daysChange({ now: 4, before: 0 }, DEC)).toBe("");
  });

  it("gives mood with its scale, calls a small difference the same, and waits for three days", () => {
    expect(moodSentence({ mood: 3.4, days: 10 }, { mood: 3.3, days: 9 }, DEC)).toBe("Your mood was 3.4 of 5 (Okay), about the same as the same days in November.");
    expect(moodSentence({ mood: 4.2, days: 10 }, { mood: 3.3, days: 9 }, DEC)).toMatch(/better than the same days in November/);
    expect(moodSentence({ mood: 4.2, days: 10 }, { mood: 3, days: 1 }, DEC)).toMatch(/from 10 days/);
    expect(moodSentence({ mood: 5, days: 2 }, { mood: 3, days: 9 }, DEC)).toBeNull();
    expect(moodSentence({ mood: null, days: 0 }, { mood: 3, days: 9 }, DEC)).toBeNull();
  });
});
