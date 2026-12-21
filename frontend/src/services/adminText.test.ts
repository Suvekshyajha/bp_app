import { describe, expect, it } from "vitest";
import type { AdminUser } from "../types";
import { filterUsers, sortUsers, statusText, usageShare, usageText } from "./adminText";

const user = (over: Partial<AdminUser> = {}): AdminUser => ({
  id: "u1", username: "Alice", email: "alice@example.com", isAdmin: false, isBlocked: false,
  mustChangePassword: false, messagesToday: 0, openSessions: 0, ...over,
});

describe("usage numbers", () => {
  it("says how much of the daily limit was used", () => {
    expect(usageText(user({ messagesToday: 12 }), 300)).toBe("12 of 300");
  });

  it("keeps the bar between empty and full, and survives a limit of 0", () => {
    expect(usageShare(user({ messagesToday: 150 }), 300)).toBe(0.5);
    expect(usageShare(user({ messagesToday: 900 }), 300)).toBe(1);
    expect(usageShare(user({ messagesToday: -4 }), 300)).toBe(0);
    expect(usageShare(user({ messagesToday: 5 }), 0)).toBe(0);
  });
});

describe("status", () => {
  it("names blocked first, then a reset waiting for a new password, else active", () => {
    expect(statusText(user({ isBlocked: true, mustChangePassword: true }))).toBe("Blocked");
    expect(statusText(user({ mustChangePassword: true }))).toBe("Must change password");
    expect(statusText(user())).toBe("Active");
  });
});

describe("sorting and finding", () => {
  const all = [
    user({ id: "a", email: "a@x.test", messagesToday: 1 }),
    user({ id: "b", email: "b@x.test", messagesToday: 9 }),
    user({ id: "c", email: "c@x.test", isBlocked: true }),
    user({ id: "d", email: "d@x.test", messagesToday: 9 }),
  ];

  it("puts blocked accounts first, then the busiest, then by e-mail, without changing the input", () => {
    const copy = [...all];
    expect(sortUsers(all).map((u) => u.id)).toEqual(["c", "b", "d", "a"]);
    expect(all).toEqual(copy);
  });

  it("finds by name or e-mail, ignoring capitals and spaces around", () => {
    expect(filterUsers(all, "  B@X ").map((u) => u.id)).toEqual(["b"]);
    expect(filterUsers(all, "alice").length).toBe(4);
    expect(filterUsers(all, "nobody")).toEqual([]);
    expect(filterUsers(all, "   ")).toBe(all);
  });
});
