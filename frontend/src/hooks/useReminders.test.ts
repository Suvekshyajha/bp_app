import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { getReminders } from "../api";
import type { Reminder } from "../services/reminders";
import { useReminders } from "./useReminders";

vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), getReminders: vi.fn() }));
afterEach(() => vi.useRealTimers());

it("looks again after a look that failed, but not for ever", async () => {
  vi.useFakeTimers({ now: new Date("2026-12-28T08:00:00Z") });
  const one = { id: "1", next_at: "2026-12-28T08:01:00Z", due_at: null, seen: true } as Reminder;
  vi.mocked(getReminders).mockResolvedValueOnce({ reminders: [one], email_available: false }).mockRejectedValue(new Error("down"));
  renderHook(() => useReminders(vi.fn()));

  await act(() => vi.advanceTimersByTimeAsync(0)); // the first answer
  await act(() => vi.advanceTimersByTimeAsync(130_000));
  expect(getReminders).toHaveBeenCalledTimes(2);
  await act(() => vi.advanceTimersByTimeAsync(70_000));
  expect(getReminders).toHaveBeenCalledTimes(3);
  await act(() => vi.advanceTimersByTimeAsync(3_600_000));
  expect(getReminders).toHaveBeenCalledTimes(4);
});
