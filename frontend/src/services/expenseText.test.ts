import { describe, expect, it } from "vitest";
import { NO_UNIT, cleanCategory, cleanUnit, formatAmount, parseAmount } from "./expenseText";

describe("parseAmount", () => {
  it.each([
    ["450", "450"],
    ["450.5", "450.5"],
    ["450.50", "450.50"],
    ["1,200", "1200"],
    ["12,345,678.90", "12345678.90"],
    ["  300 ", "300"],
    ["0.5", "0.5"],
    ["1000000000", "1000000000"],
  ])("accepts %s", (text, expected) => {
    expect(parseAmount(text)).toBe(expected);
  });

  it.each(["", "0", "0.00", "-5", "1.234", "abc", "1e9", "1000000001", "12345678901", "1,2,3", "1,23", "4 5", "₹450", "5."])(
    "refuses %j",
    (text) => {
      expect(parseAmount(text)).toBeNull();
    },
  );
});

describe("formatAmount", () => {
  it("groups thousands and trims trailing zeros", () => {
    expect(formatAmount("1250.50")).toBe("1,250.5");
    expect(formatAmount("450.00")).toBe("450");
    expect(formatAmount("5")).toBe("5");
    expect(formatAmount("1000000")).toBe("1,000,000");
    expect(formatAmount("0.25")).toBe("0.25");
  });
});

describe("cleanCategory and cleanUnit", () => {
  it("lower-cases, trims and collapses spaces", () => {
    expect(cleanCategory("  #Eating   Out ")).toBe("eating out");
    expect(cleanUnit("  KM ")).toBe("km");
  });

  it("cuts to the same limits as the server", () => {
    expect(cleanCategory("c".repeat(60))).toHaveLength(40);
    expect(cleanUnit("u".repeat(30))).toHaveLength(20);
  });

  it("uses a dash as the 'no unit' marker for a card decision", () => {
    expect(NO_UNIT).toBe("-");
  });
});

describe("parseAmount with a price that can wait", () => {
  it("accepts zero only when allowed, and still refuses anything else invalid", () => {
    expect(parseAmount("0")).toBeNull();
    expect(parseAmount("0", true)).toBe("0");
    expect(parseAmount("0.00", true)).toBe("0.00");
    expect(parseAmount("-1", true)).toBeNull();
    expect(parseAmount("abc", true)).toBeNull();
    expect(parseAmount("1.234", true)).toBeNull();
    expect(parseAmount("450", true)).toBe("450");
  });
});
