import { describe, expect, it } from "vitest";
import { periodOf, shortDay } from "./insightsPeriod";

describe("periodOf", () => {
  it("compares a running month with the same days of the month before", () => {
    expect(periodOf({ year: 2026, month: 11 }, "2026-12-24")).toMatchObject({
      from: "2026-12-01", to: "2026-12-24", days: 24, beforeFrom: "2026-11-01", beforeTo: "2026-11-24", whole: false, against: "by " + shortDay("2026-11-24"),
    });
  });

  it("compares finished months whole", () => {
    expect(periodOf({ year: 2026, month: 10 }, "2026-12-24")).toMatchObject({
      from: "2026-11-01", to: "2026-11-30", days: 30, beforeFrom: "2026-10-01", beforeTo: "2026-10-31", whole: true, against: "in October",
    });
  });

  it("stops at the end of a shorter month before", () => {
    expect(periodOf({ year: 2027, month: 2 }, "2027-03-30")).toMatchObject({ to: "2027-03-30", beforeTo: "2027-02-28", whole: false });
  });

  it("takes December as the month before January, and the last day as a whole month", () => {
    expect(periodOf({ year: 2027, month: 0 }, "2027-01-31")).toMatchObject({ beforeFrom: "2026-12-01", beforeTo: "2026-12-31", whole: true });
  });
});
