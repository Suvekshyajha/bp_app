import type { ExpenseRecord } from "../types";

// Amounts have at most two decimals, so they are added as whole cents: no
// floating-point drift ("0.1" + "0.2" is "0.3"). Used for the month breakdown
// and the headline total; the per-category totals come from the server.
const toCents = (amount: string): bigint => {
  const [whole, decimals = ""] = amount.split(".");
  return BigInt(whole) * 100n + BigInt((decimals + "00").slice(0, 2));
};

const fromCents = (cents: bigint): string => {
  const whole = cents / 100n;
  const rest = (cents % 100n).toString().padStart(2, "0").replace(/0+$/, "");
  return rest ? `${whole}.${rest}` : String(whole);
};

export function addAmounts(amounts: string[]): string {
  return fromCents(amounts.reduce((sum, amount) => sum + toCents(amount), 0n));
}

// a minus b, exact; "-60" when b is the bigger
export function subtractAmounts(a: string, b: string): string {
  const difference = toCents(a) - toCents(b);

  return difference < 0n ? "-" + fromCents(-difference) : fromCents(difference);
}

export interface MonthTotal {
  month: string; // YYYY-MM
  totals: { unit: string; total: string }[]; // one per unit, by unit name
  count: number;
}

// The records grouped by month, newest first, with one total per unit
export function monthlyTotals(records: Pick<ExpenseRecord, "amount" | "unit" | "entryDate">[]): MonthTotal[] {
  const months = new Map<string, { units: Map<string, string[]>; count: number }>();

  for (const record of records) {
    const month = record.entryDate.slice(0, 7);
    const entry = months.get(month) ?? { units: new Map(), count: 0 };

    entry.units.set(record.unit, [...(entry.units.get(record.unit) ?? []), record.amount]);
    entry.count += 1;
    months.set(month, entry);
  }

  return [...months.keys()]
    .sort()
    .reverse()
    .map((month) => {
      const entry = months.get(month)!;
      const totals = [...entry.units.keys()].sort().map((unit) => ({ unit, total: addAmounts(entry.units.get(unit)!) }));

      return { month, totals, count: entry.count };
    });
}

// The first day of the month `back` months before `now`, as YYYY-MM-DD
export function monthsBack(now: Date, back: number): string {
  const first = new Date(now.getFullYear(), now.getMonth() - back, 1);

  return `${first.getFullYear()}-${String(first.getMonth() + 1).padStart(2, "0")}-01`;
}
