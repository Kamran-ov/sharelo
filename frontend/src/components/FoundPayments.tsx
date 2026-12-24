import { useState, type ReactNode } from "react";

import { localToday } from "../lib/dates";
import { formatMoney } from "../lib/money";
import {
  amountText,
  coveredText,
  priceChangeText,
  reasonText,
  stoppedText,
  stopTrackingText,
  whenText,
  yearText,
  type PaymentSuggestion,
  type RuleDraft,
  type RuleSource,
  type TrackedPayment,
} from "../lib/subscriptions";
import type { Subscriptions } from "../pages/useSubscriptions";
import { Button, ErrorText, IconTile, List, LoadFailure, SectionTitle } from "./ui";

const SHOWN = 3;
const small = "min-h-11 rounded-md border border-line bg-card px-3 text-sm font-medium disabled:opacity-50";
const first = "min-h-11 rounded-md bg-primary px-3 text-sm font-semibold text-on-primary disabled:opacity-50";
/** The desktop table's buttons: whole class lists, since two `min-h-*` on one element do not override. */
const COMPACT = {
  small: "min-h-8 whitespace-nowrap rounded-sm border border-line bg-card px-2 text-xs font-medium hover:bg-sunken disabled:opacity-50",
  first: "min-h-8 whitespace-nowrap rounded-sm bg-primary px-2 text-xs font-semibold text-on-primary hover:bg-primary-hover disabled:opacity-50",
};

export interface FoundProps {
  subs: Subscriptions;
  currency: string;
  /** Opens the rule form, filled in; nothing is saved before its Save. */
  onRule: (draft: RuleDraft, source: RuleSource, byBank: boolean) => void;
}

export function YearlyTotal({ subs }: { subs: Subscriptions }) {
  if (!subs.total.data) return null;
  return (
    <p className="text-sm text-muted tabular-nums" data-testid="subscriptions-year">
      {yearText(subs.total.data.total_cents ?? 0, subs.total.data.per_month_cents ?? 0)}
    </p>
  );
}

function PaymentHead({ label, amount, children }: { label: string; amount: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-3">
      <IconTile name="repeat" />
      <div className="min-w-0 flex-1">
        <div className="break-words font-semibold">{label}</div>
        <div className="break-words text-sm text-muted">{children}</div>
      </div>
      <span className="shrink-0 font-heading font-semibold tabular-nums">{amount}</span>
    </div>
  );
}

/** The suggested action comes first and is the filled button; the reason stands under them. */
export function SuggestionActions({ row, subs, currency, onRule, compact }: FoundProps & { row: PaymentSuggestion; compact?: boolean }) {
  const look = compact ? COMPACT : { small, first };
  const track = (
    <button key="track" type="button" className={row.default_action === "track" ? look.first : look.small} disabled={subs.busy} aria-label={`Only track ${row.label}`} onClick={() => void subs.answer(row.expense, "track")}>
      Only track
    </button>
  );
  const draft = row.rule_draft;
  const rule = draft && (
    <button key="rule" type="button" className={row.default_action === "rule" ? look.first : look.small} disabled={subs.busy} aria-label={`Create recurring rule for ${row.label}`} onClick={() => onRule(draft, { from_suggestion: row.expense }, row.by_bank)}>
      Create recurring rule
    </button>
  );
  const reason = reasonText(row.reason, currency);
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-2">
        {row.default_action === "track" ? [track, rule] : [rule, track]}
        <button type="button" className={look.small} disabled={subs.busy} aria-label={`${row.label} is not recurring`} onClick={() => void subs.answer(row.expense, "dismiss")}>
          Not recurring
        </button>
      </div>
      {reason && (
        <p className="break-words text-xs text-muted" data-testid="track-reason">
          {reason}
        </p>
      )}
      {subs.error?.key === `s${row.expense}` && <ErrorText>{subs.error.text}</ErrorText>}
    </div>
  );
}

/** What is worth knowing about a tracked payment, one line each. */
export function TrackedNotes({ row, currency }: { row: TrackedPayment; currency: string }) {
  const today = localToday();
  const price = priceChangeText(row, currency, today);
  const stopped = stoppedText(row, today);
  const covered = coveredText(row);
  return (
    <>
      {price && (
        <p className="break-words text-sm font-medium" data-testid="price-change">
          {price}
        </p>
      )}
      {stopped && (
        <p className="break-words text-sm text-muted" data-testid="stopped">
          {stopped}. Not in the yearly total.
        </p>
      )}
      {covered && (
        <p className="break-words text-sm text-muted" data-testid="covered">
          {covered}
        </p>
      )}
    </>
  );
}

/** A rule can take a tracked payment's place while it arrives and no rule stands for it. */
export const canBecomeRule = (row: TrackedPayment): RuleDraft | null => (row.stopped || row.counted_by_rule ? null : (row.rule_draft ?? null));

export function Suggestions({ subs, currency, onRule }: FoundProps) {
  const [all, setAll] = useState(false);
  const rows = subs.found.data?.suggestions ?? [];
  if (!rows.length) return null;
  const today = localToday();
  return (
    <section aria-label="Found in your expenses">
      <SectionTitle>Found in your expenses</SectionTitle>
      <List>
        {(all ? rows : rows.slice(0, SHOWN)).map((r) => (
          <li key={r.expense} className="space-y-2 px-4 py-3.5" data-testid="found-row">
            <PaymentHead label={r.label} amount={amountText(r.amount_cents ?? 0, r.currency, currency)}>
              {whenText(r, today)}
              <br />
              {formatMoney(r.per_year_cents)} a year
            </PaymentHead>
            <SuggestionActions row={r} subs={subs} currency={currency} onRule={onRule} />
          </li>
        ))}
      </List>
      {rows.length > SHOWN && !all && (
        <Button variant="ghost" onClick={() => setAll(true)}>
          Show all {rows.length}
        </Button>
      )}
    </section>
  );
}

export function Tracked({ subs, currency, onRule, highlight }: FoundProps & { highlight: string }) {
  const [asking, setAsking] = useState<number | null>(null);
  const rows = subs.found.data?.tracked ?? [];
  if (!rows.length) return null;
  const today = localToday();
  return (
    <section aria-label="Tracked">
      <SectionTitle>Tracked</SectionTitle>
      <List>
        {rows.map((r) => {
          const draft = canBecomeRule(r);
          const lit = highlight === `#sub-${r.id}`;
          return (
            <li key={r.id} id={`sub-${r.id}`} data-testid="tracked-row" data-highlight={lit ? "true" : "false"} className={`space-y-2 px-4 py-3.5 ${lit ? "bg-highlight-soft" : ""}`}>
              <PaymentHead label={r.label} amount={r.amount_cents === null ? "—" : amountText(r.amount_cents, r.currency, currency)}>
                {r.stopped ? r.frequency : whenText(r, today)}
                {!r.stopped && (
                  <>
                    <br />
                    {formatMoney(r.per_year_cents)} a year
                  </>
                )}
              </PaymentHead>
              <TrackedNotes row={r} currency={currency} />
              <div className="flex flex-wrap gap-2">
                {draft && (
                  <button type="button" className={small} disabled={subs.busy} aria-label={`Create recurring rule for ${r.label}`} onClick={() => onRule(draft, { from_tracked: r.id }, r.by_bank)}>
                    Create recurring rule
                  </button>
                )}
                <button type="button" className={small} disabled={subs.busy} aria-label={`Stop tracking ${r.label}`} onClick={() => setAsking(r.id)}>
                  Stop tracking
                </button>
              </div>
              {asking === r.id && (
                <div role="alertdialog" aria-label="Confirm stop tracking" className="space-y-2 rounded-card border border-line bg-ground p-3">
                  <p className="break-words">{stopTrackingText(r.label)}</p>
                  <div className="flex gap-2">
                    <Button className="flex-1" onClick={() => setAsking(null)}>
                      Keep
                    </Button>
                    <button
                      type="button"
                      className={`${first} flex-1`}
                      disabled={subs.busy}
                      onClick={() => {
                        setAsking(null);
                        void subs.stop(r.id);
                      }}
                    >
                      Stop
                    </button>
                  </div>
                </div>
              )}
              {subs.error?.key === `t${r.id}` && <ErrorText>{subs.error.text}</ErrorText>}
            </li>
          );
        })}
      </List>
    </section>
  );
}

export function NotRecurring({ subs }: { subs: Subscriptions }) {
  const rows = subs.found.data?.dismissed ?? [];
  if (!rows.length) return null;
  return (
    <details className="pt-5" data-testid="not-recurring">
      <summary className="min-h-11 cursor-pointer px-1 py-2 font-heading text-md font-semibold">Not recurring ({rows.length})</summary>
      <List>
        {rows.map((r) => (
          <li key={r.id} className="px-4 py-2.5">
            <div className="flex items-center justify-between gap-3">
              <span className="min-w-0 break-words">{r.label}</span>
              <button type="button" className={`${small} shrink-0`} disabled={subs.busy} aria-label={`Suggest ${r.label} again`} onClick={() => void subs.suggestAgain(r.id)}>
                Suggest again
              </button>
            </div>
            {subs.error?.key === `d${r.id}` && <ErrorText>{subs.error.text}</ErrorText>}
          </li>
        ))}
      </List>
    </details>
  );
}

/** An answer that was refused because its row is gone (somebody else answered it first). */
function LostRowError({ subs }: { subs: Subscriptions }) {
  const d = subs.found.data;
  if (!subs.error || !d) return null;
  const keys = [...d.suggestions.map((r) => `s${r.expense}`), ...d.tracked.map((r) => `t${r.id}`), ...d.dismissed.map((r) => `d${r.id}`)];
  return keys.includes(subs.error.key) ? null : <ErrorText>{subs.error.text}</ErrorText>;
}

/** Only this part's own failure: the rules below still show. */
export function FoundFailure({ subs, className }: { subs: Subscriptions; className?: string }) {
  const failed = [subs.found, subs.total].filter((q) => q.isError);
  if (failed.length < 1) return <LostRowError subs={subs} />; // load-state: this block IS the error state
  return (
    <LoadFailure
      className={className}
      label="found payments"
      error={failed[0].error}
      retrying={failed.some((q) => q.isFetching)}
      onRetry={() => failed.forEach((q) => void q.refetch())}
    />
  );
}
