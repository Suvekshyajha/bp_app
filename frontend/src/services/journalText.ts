// Small rules of the journal: dates in the user's own calendar, word count,
// the date filters and the three formatting marks.

export type DateFilter = "all" | "week" | "month";

export type Format = "bold" | "italic" | "list";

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

export function applyFormat(
  text: string, start: number, end: number, format: Format,
): { text: string; start: number; end: number } {
  if (format === "list") {
    const from = text.slice(0, start).lastIndexOf("\n") + 1;
    const listed = text.slice(from, end).split("\n").map((line) => "- " + line).join("\n");
    return {
      text: text.slice(0, from) + listed + text.slice(end),
      start: from,
      end: from + listed.length,
    };
  }

  const mark = format === "bold" ? "**" : "*";
  return {
    text: text.slice(0, start) + mark + text.slice(start, end) + mark + text.slice(end),
    start: start + mark.length,
    end: end + mark.length,
  };
}
