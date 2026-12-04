import { describe, expect, it } from "vitest";
import { applyFormat, countWords, dateRange, localDate } from "./journalText";

describe("journal text helpers", () => {
  it("gives the user's own calendar day", () => {
    expect(localDate(new Date(2026, 0, 5, 0, 30))).toBe("2026-01-05");
    expect(localDate(new Date(2026, 11, 31, 23, 59))).toBe("2026-12-31");
  });

  it("counts words, not formatting marks", () => {
    expect(countWords("")).toBe(0);
    expect(countWords("  **Big** day\n- one more  ")).toBe(4);
  });

  it("takes a week from Monday to Sunday, also on a Sunday and across a month", () => {
    expect(dateRange("week", new Date(2026, 11, 4))).toEqual({ from: "2026-11-30", to: "2026-12-06" });
    expect(dateRange("week", new Date(2026, 11, 6))).toEqual({ from: "2026-11-30", to: "2026-12-06" });
  });

  it("takes a whole month, leap February included, and nothing for all", () => {
    expect(dateRange("month", new Date(2028, 1, 10))).toEqual({ from: "2028-02-01", to: "2028-02-29" });
    expect(dateRange("all", new Date())).toEqual({});
  });

  it("wraps the selection in bold or italic marks and lists lines", () => {
    expect(applyFormat("a big day", 2, 5, "bold").text).toBe("a **big** day");
    expect(applyFormat("a big day", 2, 5, "italic").text).toBe("a *big* day");
    expect(applyFormat("one\ntwo", 0, 7, "list").text).toBe("- one\n- two");
  });
});
