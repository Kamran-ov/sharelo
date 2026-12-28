/** The browser's local calendar day as YYYY-MM-DD (toISOString would be UTC: yesterday after midnight in Rome). */
export function localToday(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** The calendar day before a YYYY-MM-DD, never "minus 24 hours" (a clock change has 23 or 25). */
export function dayBefore(date: string): string {
  const [y, m, d] = date.split("-").map(Number);
  return localToday(new Date(y, m - 1, d - 1));
}

/**
 * The calendar date of a server timestamp in `zone` (the server's, `/api/me` `time_zone`), as
 * YYYY-MM-DD. Never the phone's zone and never `iso.slice(0, 10)` (UTC): a run at 00:30 Rome is
 * that day in Rome, wherever the phone is (044 class 18).
 */
export function dateInZone(iso: string, zone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(iso));
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** "2026-10-31" → "2026-10"; the date is a plain string, never parsed through Date. */
export const monthKey = (date: string) => date.slice(0, 7);

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export function monthLabel(key: string): string {
  const [year, month] = key.split("-");
  return `${MONTHS[Number(month) - 1]} ${year}`;
}

/** "2026-12-24" → "24 Dec". */
export function shortDay(date: string): string {
  const [, month, day] = date.split("-");
  return `${Number(day)} ${MONTHS[Number(month) - 1].slice(0, 3)}`;
}
