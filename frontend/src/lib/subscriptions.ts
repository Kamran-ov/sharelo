// Ticket 066: every sentence about found and tracked payments, for both layouts. No arithmetic:
// amounts, dates and the yearly cost come from the server as they are.
import type { Schemas } from "../api";
import { monthLabel } from "./dates";
import { formatMoney } from "./money";
import type { RuleLike } from "./ruleBody";

export type FoundPayments = Schemas["FoundSubscriptions"];
export type PaymentSuggestion = FoundPayments["suggestions"][number];
export type TrackedPayment = FoundPayments["tracked"][number];
export type RuleDraft = NonNullable<PaymentSuggestion["rule_draft"]>;
type Reason = NonNullable<PaymentSuggestion["reason"]>;

/** What a new rule takes the place of; exactly the extra key `POST recurring/` takes. */
export type RuleSource = { from_suggestion: number } | { from_tracked: number };

/** "11.99", or "11.99 USD" when the payment is not in the group's currency. */
export const amountText = (cents: number, currency: string, groupCurrency: string) =>
  `${formatMoney(cents)}${currency === groupCurrency ? "" : ` ${currency}`}`;

/** "November", with the year when it is not today's. Dates stay plain strings (044). */
function monthText(date: string, today: string): string {
  const [month, year] = monthLabel(date.slice(0, 7)).split(" ");
  return year === today.slice(0, 4) ? month : `${month} ${year}`;
}

/** "2 November", with the year when it is not today's. */
export function dayText(date: string, today: string): string {
  return `${Number(date.slice(8, 10))} ${monthText(date, today)}`;
}

/** Same words as the push, `ledger/services/notifications.py:price_message`. */
export function priceChangeText(p: Pick<TrackedPayment, "price_change" | "currency">, groupCurrency: string, today: string): string | null {
  const c = p.price_change;
  if (!c) return null;
  const code = p.currency === groupCurrency ? "" : ` ${p.currency}`;
  const sign = c.per_year_cents < 0 ? "" : "+"; // formatMoney writes the minus
  return `${formatMoney(c.old_cents)} → ${formatMoney(c.new_cents)}${code} since ${monthText(c.since, today)}, ${sign}${formatMoney(c.per_year_cents)}${code} a year`;
}

/** For a payment that still arrives; a stopped one has `stoppedText` instead. */
export function whenText(p: Pick<TrackedPayment, "frequency" | "last_date" | "next_date">, today: string): string {
  if (!p.last_date || !p.next_date) return p.frequency;
  return `${p.frequency} · last ${dayText(p.last_date, today)} · next ${dayText(p.next_date, today)}`;
}

/** For a payment that no longer arrives; null while it does. */
export function stoppedText(p: Pick<TrackedPayment, "stopped" | "last_date">, today: string): string | null {
  if (!p.stopped) return null;
  return p.last_date ? `Not seen since ${dayText(p.last_date, today)}` : "No payments found";
}

export const BANK_WARNING = "This also arrives with your bank import. A rule would record it a second time.";

/** Why "Only track" comes first; "" when a rule does. */
export function reasonText(reason: Reason, groupCurrency: string): string {
  if (reason === "bank") return BANK_WARNING;
  if (reason === "weekly") return "Rules can be monthly or yearly.";
  if (reason === "foreign") return `The amount in ${groupCurrency} moves with the exchange rate, and a rule has a fixed amount.`;
  return "";
}

export function coveredText(p: Pick<TrackedPayment, "counted_by_rule">): string | null {
  const r = p.counted_by_rule;
  return r ? `Counted as your recurring rule ${r.description}, ${formatMoney(r.amount_cents)}` : null;
}

export const yearText = (cents: number, monthCents: number) => `Subscriptions per year ${formatMoney(cents)} · ${formatMoney(monthCents)} a month`;

export const stopTrackingText = (label: string) => `Stop tracking ${label}? It moves to “Not recurring”, and nothing from this shop is suggested again. Your expenses stay.`;

/** The rule form reads a draft like a stored rule (`initialRuleValues`), but saves a new one. */
export const draftRule = (d: RuleDraft): RuleLike => ({
  ...d,
  payer: d.payer ?? 0, // 076: null when the usual payer's access ended; the form then starts with me
  id: 0,
  split_params: d.split_params as Record<string, unknown>,
  next_date: d.start_date,
  end_date: null,
  paused: false,
});
