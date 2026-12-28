import { expect, it } from "vitest";
import { dueOnes, nextLook, type Reminder } from "./reminders";

const NOW = Date.parse("2026-12-28T10:00:00Z");
const one = (change: Partial<Reminder>): Reminder => ({
  id: "a", text: "x", day: "2026-12-28", time: "10:00", zone: "UTC", repeat: "none", email: false, next_at: null, due_at: null, late: false, seen: true, ...change,
});

it("looks again a little after the next reminder is due", () => {
  expect(nextLook([one({ next_at: "2026-12-28T12:00:00Z" }), one({ next_at: "2026-12-28T10:10:00Z" })], NOW)).toBe(10 * 60_000 + 65_000);
});

it("never asks on a fixed beat: nothing to come, or a far one, sets no timer", () => {
  expect(nextLook([], NOW)).toBeNull();
  expect(nextLook([one({})], NOW)).toBeNull();
  expect(nextLook([one({ next_at: "2027-03-01T10:00:00Z" })], NOW)).toBeNull();
});

it("a time that has just passed waits for the server's next minute", () => {
  expect(nextLook([one({ next_at: "2026-12-28T09:59:00Z" })], NOW)).toBe(65_000);
});

it("only what went off and was not ticked is due", () => {
  const due = one({ id: "b", due_at: "2026-12-28T09:00:00Z", seen: false });
  expect(dueOnes([one({}), due, one({ due_at: "2026-12-28T09:00:00Z" })])).toEqual([due]);
});
