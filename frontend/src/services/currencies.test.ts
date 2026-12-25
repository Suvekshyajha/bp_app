import { describe, expect, it } from "vitest";
import { unitName } from "./currencies";

describe("how a currency is written", () => {
  it("writes rupees as Rs and codes in capitals", () => {
    expect(["rs", "RS", "Rs."].map(unitName)).toEqual(["Rs", "Rs", "Rs"]);
    expect(["usd", "Npr"].map(unitName)).toEqual(["USD", "NPR"]);
  });

  it("leaves everything that is not a currency code as it was typed", () => {
    expect(["", "packets", "km", "cup", "$", "euros"].map(unitName)).toEqual(["", "packets", "km", "cup", "$", "euros"]);
  });
});
