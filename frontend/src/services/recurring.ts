import type { Repeat } from "./reminders";

// A rule that adds a record to a spending list on its days
export interface RecurringDraft {
  list_id: string;
  amount: string; // a decimal number as text
  unit: string;
  category: string;
  repeat: Exclude<Repeat, "none">;
  start: string; // YYYY-MM-DD
  end: string | null; // the last day it may add
  zone: string;
  paused: boolean;
}

export interface RecurringRule extends RecurringDraft {
  id: string;
  next: string | null; // null: it is over
  stopped: string; // "full": it paused itself, there was no room for another record
}
