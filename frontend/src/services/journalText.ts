// Small rules of the journal: dates in the user's own calendar, word count,
// and the date filters.

export type DateFilter = "all" | "week" | "month";

const two = (value: number) => String(value).padStart(2, "0");

// YYYY-MM-DD as the user's device sees the day (toISOString would give UTC)
export function localDate(moment: Date): string {
  return moment.getFullYear() + "-" + two(moment.getMonth() + 1) + "-" + two(moment.getDate());
}

export function readableDate(day: string): string {
  const [year, month, date] = day.split("-").map(Number);
  return new Date(year, month - 1, date).toLocaleDateString(undefined, {
    weekday: "short", day: "numeric", month: "short", year: "numeric",
  });
}

export function dateRange(filter: DateFilter, today: Date): { from?: string; to?: string } {
  if (filter === "all") return {};

  const year = today.getFullYear();
  const month = today.getMonth();

  if (filter === "month") {
    return { from: localDate(new Date(year, month, 1)), to: localDate(new Date(year, month + 1, 0)) };
  }

  const monday = today.getDate() - ((today.getDay() + 6) % 7);
  return {
    from: localDate(new Date(year, month, monday)),
    to: localDate(new Date(year, month, monday + 6)),
  };
}

export function countWords(text: string): number {
  return text.split(/\s+/).filter((word) => /[\p{L}\p{N}]/u.test(word)).length;
}
