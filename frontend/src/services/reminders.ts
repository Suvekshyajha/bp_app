// What the bell and the Reminders card know about reminders. A reminder's day and time belong to its own time zone;
// "next_at" and "due_at" are moments, shown in the time of this device.

export type Repeat = "none" | "daily" | "weekly" | "monthly";

export interface ReminderDraft {
  text: string;
  day: string; // YYYY-MM-DD
  time: string; // HH:MM
  zone: string;
  repeat: Repeat;
  email: boolean;
}

export interface Reminder extends ReminderDraft {
  id: string;
  next_at: string | null; // null: it is over
  due_at: string | null; // when it went off last
  late: boolean;
  seen: boolean;
}

export interface Reminders {
  reminders: Reminder[];
  email_available: boolean;
}

export const REPEATS: { value: Repeat; label: string }[] = [
  { value: "none", label: "Once" },
  { value: "daily", label: "Every day" },
  { value: "weekly", label: "Every week" },
  { value: "monthly", label: "Every month" },
];

export const repeatText = (repeat: Repeat) => REPEATS.find((one) => one.value === repeat)?.label ?? "Once";

export const deviceZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

export const momentText = (moment: string) =>
  new Date(moment).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export const dueOnes = (all: Reminder[]) => all.filter((one) => one.due_at !== null && !one.seen);

const AFTER_DUE_MS = 65_000; // the server looks once a minute
const LONGEST_WAIT_MS = 24 * 60 * 60 * 1000;

// How long until the list is worth reading again, or null. The page never asks on a fixed beat: every request renews
// the login, so a bell that did would keep a forgotten tab logged in for ever.
export function nextLook(all: Reminder[], now: number): number | null {
  const next = Math.min(...all.flatMap((one) => (one.next_at ? [Date.parse(one.next_at)] : [])));
  const wait = Math.max(next - now, 0) + AFTER_DUE_MS;

  return Number.isFinite(next) && wait <= LONGEST_WAIT_MS ? wait : null;
}

// Tells the bell and the card of this tab that reminders changed. Only the fact, never what.
const listeners = new Set<() => void>();

export const remindersChanged = () => listeners.forEach((listener) => listener());

export function onRemindersChange(listener: () => void): () => void {
  listeners.add(listener);

  return () => void listeners.delete(listener);
}
