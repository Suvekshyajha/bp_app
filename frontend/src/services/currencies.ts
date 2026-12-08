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

export function currencyOptions(): { value: string; label: string }[] {
  const names = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(undefined, { type: "currency" }) : null;
  return [...new Set([...FIRST, ...known()])].map((code) => ({ value: code, label: nameOf(code, names) }));
}
