import { describe, expect, it } from "vitest";
import { changedMessage, checkNewPassword } from "./passwordCheck";

describe("checkNewPassword", () => {
  it("accepts a good new password that was repeated", () => {
    expect(checkNewPassword("old-password", "a-new-passphrase", "a-new-passphrase")).toBe("");
  });

  it("asks for at least 8 characters", () => {
    expect(checkNewPassword("old-password", "short", "short")).toMatch(/at least 8/);
    expect(checkNewPassword("old-password", "1234567", "1234567")).toMatch(/at least 8/);
    expect(checkNewPassword("old-password", "12345678", "12345678")).not.toMatch(/at least 8/);
  });

  it("refuses an endless password, the same limit as the server", () => {
    const huge = "x".repeat(1025);
    expect(checkNewPassword("old-password", huge, huge)).toMatch(/too long/);
  });

  it("refuses the current password again", () => {
    expect(checkNewPassword("same-password-1", "same-password-1", "same-password-1")).toMatch(/different/);
  });

  it("asks for the same password twice", () => {
    expect(checkNewPassword("old-password", "a-new-passphrase", "a-new-passphras")).toMatch(/do not match/);
  });
});

describe("changedMessage", () => {
  it("says how many other devices were signed out", () => {
    expect(changedMessage(0)).toMatch(/not signed in on any other device/);
    expect(changedMessage(1)).toMatch(/other device was signed out/);
    expect(changedMessage(3)).toMatch(/3 other devices were signed out/);
  });
});
