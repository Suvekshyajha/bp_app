// The calendar day on this device as YYYY-MM-DD. Built from the local date parts: toISOString() would give the
// UTC day, which is tomorrow's date for someone who studies late in the evening west of Greenwich (and
// yesterday's for the early morning east of it), so a card could be reviewed on the wrong day.
export function localToday(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");

  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
