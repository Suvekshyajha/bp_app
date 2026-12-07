// Small rules for the numbers users type: the same ones the server enforces,
// so the form can say "not valid" before anything is sent.

export const MAX_CATEGORY_CHARS = 40;
export const MAX_UNIT_CHARS = 20;
export const MAX_AMOUNT = 1_000_000_000;

// In a card decision: "the user cleared the unit" (an empty unit means "as proposed")
export const NO_UNIT = "-";

const AMOUNT = /^(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?$/;

// A plain positive number with up to two decimals ("1,200" and "450.5" are fine),
// as text without separators; null for anything else
export function parseAmount(text: string, allowZero = false): string | null {
  const typed = text.trim();

  if (!AMOUNT.test(typed)) return null;

  const plain = typed.replace(/,/g, "");
  const value = Number(plain);

  return (allowZero ? value >= 0 : value > 0) && value <= MAX_AMOUNT ? plain : null;
}

// "1250.50" -> "1,250.5": thousands grouped, trailing zeros dropped
export function formatAmount(amount: string): string {
  const [whole, decimals = ""] = amount.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const trimmed = decimals.replace(/0+$/, "");

  return trimmed ? `${grouped}.${trimmed}` : grouped;
}

const tidy = (text: string, limit: number) =>
  text.trim().replace(/^#+/, "").trim().replace(/\s+/g, " ").toLowerCase().slice(0, limit);

export const cleanCategory = (text: string): string => tidy(text, MAX_CATEGORY_CHARS);

export const cleanUnit = (text: string): string => tidy(text, MAX_UNIT_CHARS);
