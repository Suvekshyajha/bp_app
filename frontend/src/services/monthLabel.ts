import type { Month } from "./journalStats";

// "December 2026", in the reader's language
export const monthName = (shown: Month): string =>
  new Date(shown.year, shown.month, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" });
