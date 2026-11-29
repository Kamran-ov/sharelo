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

/** Display only: "4210" → "42.10". Locale-free, no grouping, built from integer division. */
export function formatCents(cents: number): string {
  const abs = Math.abs(cents);
  const sign = cents < 0 ? "-" : "";
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, "0")}`;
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
