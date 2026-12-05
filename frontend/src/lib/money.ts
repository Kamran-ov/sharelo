const MAX_WHOLE_DIGITS = 9;

/** "12,50" / "12.50" / "12" / ".50" → cents. Integer maths on the digits; null for anything else. */
export function parseAmount(text: string): number | null {
  const match = /^(\d*)(?:[.,](\d{1,2}))?$/.exec(text.trim());
  if (!match) return null;
  const [, whole, frac = ""] = match;
  if ((whole === "" && frac === "") || whole.length > MAX_WHOLE_DIGITS) return null;
  const cents = Number(whole || "0") * 100 + Number(frac.padEnd(2, "0") || "0");
  return cents > 0 ? cents : null;
}

/**
 * An input's starting text: "4210" → "42.10". No grouping, so `parseAmount` reads it back.
 * Never for display (044 class 13): shown amounts use `formatMoney`; guard/money.test.ts.
 */
export function centsToInput(cents: number): string {
  const abs = Math.abs(cents);
  const sign = cents < 0 ? "-" : "";
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
}

/**
 * Every displayed amount: "1234567" → "12,345.67", negatives with U+2212. English only (no i18n);
 * the backend's push text (`notifications.format_cents`) groups the same way.
 */
export function formatMoney(cents: number): string {
  const [whole, frac] = centsToInput(Math.abs(cents)).split("."); // money-input: grouped right below
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${cents < 0 ? "−" : ""}${grouped}.${frac}`;
}

/** Like `parseAmount` but zero is an amount: the Settle sheet sends it so the server refuses it. */
export function parseAmountForSubmit(text: string): number | null {
  const match = /^(\d*)(?:[.,](\d{1,2}))?$/.exec(text.trim());
  if (match && (match[1] !== "" || match[2] !== undefined) && Number(match[1] || "0") === 0 && Number(match[2] ?? "0") === 0) return 0;
  return parseAmount(text);
}

const RATE_PLACES = 8;
const RATE_SCALE = 10n ** BigInt(RATE_PLACES);

/** n / d rounded half to even, for n ≥ 0 and d > 0. */
function divHalfEven(n: bigint, d: bigint): bigint {
  const q = n / d;
  const twice = (n % d) * 2n;
  if (twice > d || (twice === d && q % 2n === 1n)) return q + 1n;
  return q;
}

/**
 * Integer mirror of `ledger.services.rates.convert_with_rate`: the rate quantized half-even to
 * 8 places, then cents × rate rounded half-even to a whole cent. BigInt only, never a float, so
 * the figure the sheet shows is the figure the server saves (039). Null for a malformed rate.
 */
export function convertWithRate(cents: number, rate: string): number | null {
  const match = /^(\d+)(?:\.(\d+))?$/.exec(rate.trim());
  if (!match || !Number.isSafeInteger(cents)) return null;
  const [, whole, frac = ""] = match;
  const units =
    frac.length <= RATE_PLACES
      ? BigInt(whole + frac.padEnd(RATE_PLACES, "0"))
      : divHalfEven(BigInt(whole + frac), 10n ** BigInt(frac.length - RATE_PLACES));
  const sign = cents < 0 ? -1n : 1n;
  return Number(sign * divHalfEven(BigInt(Math.abs(cents)) * units, RATE_SCALE));
}
