import { ApiError, type Schemas, type Transfer } from "../api";
import { formatMoney } from "./money";

export type PayOut = Schemas["PayOut"];
export type PayService = PayOut["services"][number];
export type PaymentDetails = Schemas["PaymentDetails"];

export const SERVICE_NAME: Record<PayService["service"], string> = { revolut: "Revolut", wise: "Wise", paypal: "PayPal" };

/** Pay: only my own debt, and only to an account, because a guest cannot enter payment details. */
export const canPay = (t: Transfer, me: number | null): boolean => t.from_member === me && t.to_profile !== null;
/** Remind: only what I am owed. */
export const canRemind = (t: Transfer, me: number | null): boolean => t.to_member === me;

export const reminderText = (name: string, cents: number, currency: string, group: string): string =>
  `Hi ${name}, a friendly reminder: ${formatMoney(cents)} ${currency} to me is still open in "${group}". Thanks!`;

/** "NL91 ABNA 0417 1643 00", as on a bank card. */
export const groupedIban = (iban: string): string => iban.replace(/(.{4})(?=.)/g, "$1 ");

/** One path for all dark squares of a QR code; each row of the code is a string of 0 and 1. */
export function qrPath(rows: string[]): string {
  return rows.flatMap((row, y) => [...row.matchAll(/1+/g)].map((run) => `M${run.index} ${y}h${run[0].length}v1h-${run[0].length}z`)).join("");
}

/** What the server says, without the code it puts in front. */
export function said(e: unknown): string {
  if (!(e instanceof ApiError)) return "Something went wrong";
  const detail = e.detail || e.code;
  return detail.startsWith(`${e.code}: `) ? detail.slice(e.code.length + 2) : detail;
}

/** Yes came too late or twice in another way: the server recorded nothing now, and asking again would not change that. */
export const isAnsweredAlready = (e: unknown): boolean =>
  e instanceof ApiError && ["payment_amount_differs", "payment_undone", "payment_recorded_meanwhile"].includes(e.code);
