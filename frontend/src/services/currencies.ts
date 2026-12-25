// The currencies offered in the unit dropdown: the ones people here use first,
// then every currency the browser knows.
const FIRST = ["rs", "inr", "npr", "usd", "eur", "gbp"];

const FALLBACK = (
  "aed aud bdt brl btn cad chf cny dkk egp hkd idr ils jpy kes krw kwd lkr mmk mvr mxn myr ngn nok nzd " +
  "omr php pkr pln qar rub sar sek sgd thb try twd uah vnd zar"
).split(" ");

function known(): string[] {
  const supported = (Intl as unknown as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf;
  return supported ? supported("currency").map((code) => code.toLowerCase()) : FALLBACK;
}

function nameOf(code: string, names: Intl.DisplayNames | null): string {
  if (code === "rs") return "Rs (rupees)";
  const upper = code.toUpperCase();
  const name = names?.of(upper);
  return name && name !== upper ? `${upper} (${name})` : upper;
}

// Codes that are also everyday units ("2 cup", "3 pen"): as a unit they mean the thing, not the currency
const ALSO_THINGS = ["all", "cup", "gel", "mop", "pen", "top"];
const SPELLINGS = ["rupee", "rupees", "रु", "रू", "रुपैयाँ", "₹", "$", "€", "£", "dollar", "dollars", "euro", "euros"];
const CURRENCIES = new Set([...FIRST, ...known().filter((code) => !ALSO_THINGS.includes(code)), ...SPELLINGS]);

// Whether a unit is money ("Rs", "npr", "$") and not a quantity ("packets", "km"). No unit at all is neither.
export const isCurrency = (unit: string): boolean => CURRENCIES.has(unit.trim().replace(/\.$/, "").toLowerCase());

// How a currency is written on a page: "rs" as "Rs", "usd" as "USD". Any other unit stays as the user typed it.
export function unitName(unit: string): string {
  const key = unit.trim().replace(/\.$/, "").toLowerCase();

  if (key === "rs") return "Rs";

  return isCurrency(unit) && /^[a-z]{3}$/.test(key) ? key.toUpperCase() : unit;
}

export function currencyOptions(): { value: string; label: string }[] {
  const names = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(undefined, { type: "currency" }) : null;
  return [...new Set([...FIRST, ...known()])].map((code) => ({ value: code, label: nameOf(code, names) }));
}
