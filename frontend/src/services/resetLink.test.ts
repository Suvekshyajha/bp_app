import { describe, expect, it } from "vitest";
import { readResetToken } from "./resetLink";

const TOKEN = "Ab3_-xYz9QwErTyUiOpAsDfGhJkLzXcVbNm012345678";

describe("readResetToken", () => {
  it("reads the secret from the part after the #", () => {
    expect(readResetToken("#token=" + TOKEN)).toBe(TOKEN);
    expect(readResetToken("token=" + TOKEN)).toBe(TOKEN);
  });

  it("gives nothing when there is no usable secret", () => {
    expect(readResetToken("")).toBe("");
    expect(readResetToken("#")).toBe("");
    expect(readResetToken("#other=1")).toBe("");
    expect(readResetToken("#token=")).toBe("");
    expect(readResetToken("#token=short")).toBe("");
  });

  it("refuses a value with characters the server never makes", () => {
    expect(readResetToken("#token=" + "a".repeat(30) + "<script>")).toBe("");
    expect(readResetToken("#token=" + "a".repeat(30) + "%20x")).toBe("");
    expect(readResetToken("#token=" + "a".repeat(201))).toBe("");
  });
});
