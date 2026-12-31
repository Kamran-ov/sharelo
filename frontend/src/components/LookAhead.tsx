// Ticket 080: the Look ahead card (phone and desktop) and the list of known payments it shares
// with Next 30 days on the Recurring page.
import { useState } from "react";
import { Link } from "react-router-dom";

import type { GroupDetail } from "../api";
import { subscriptionLink } from "../lib/insights";
import { basisText, expectedText, FIRST_ROWS, hasLookAhead, leftOutText, unansweredLines, whenText, type LookAhead, type PlannedPayment } from "../lib/lookAhead";
import { formatMoney } from "../lib/money";
import type { Measure } from "../lib/people";

export function PlannedList({ rows, today, here }: { rows: PlannedPayment[]; today: string; /** Payments of other groups say which one. */ here: number }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, FIRST_ROWS);
  return (
    <>
      <ul>
        {shown.map((p) => (
          <li key={p.key} className="border-t border-line-subtle" data-testid="planned-row" data-state={p.state}>
            <Link to={subscriptionLink({ group_id: p.group_id, rule_id: p.rule_id ?? undefined, tracked_id: p.tracked_id ?? undefined })} className="flex min-h-11 items-center justify-between gap-2 px-4 py-2 text-sm text-ink hover:bg-sunken">
              <span className="flex min-w-0 flex-col">
                <span className="break-words font-medium">{p.label}</span>
                <span className="text-xs text-muted">
                  {whenText(p, today)}
                  {p.group_id !== here ? ` · ${p.group_name}` : ""}
                </span>
              </span>
              <b className="shrink-0 tabular-nums">{formatMoney(p.cents)}</b>
            </Link>
          </li>
        ))}
      </ul>
      {rows.length > FIRST_ROWS && (
        <button type="button" className="min-h-11 px-4 text-xs font-semibold text-primary" onClick={() => setAll((v) => !v)}>
          {all ? "Show fewer" : `Show all ${rows.length}`}
        </button>
      )}
    </>
  );
}

function Part({ label, note, cents, testid }: { label: string; note?: string | null; cents: number; testid: string }) {
  return (
    <div className="flex items-baseline justify-between gap-2 px-4 py-2 text-sm">
      <span className="min-w-0">
        {label}
        {note && <span className="block text-xs text-muted">{note}</span>}
      </span>
      <b className="shrink-0 tabular-nums" data-testid={testid}>
        {formatMoney(cents)}
      </b>
    </div>
  );
}

export function LookAheadCard({ data: d, by, here, group, measure }: { data: LookAhead; /** "by 31 December" */ by: string; here: number; group: Pick<GroupDetail, "kind"> | null; measure: Measure }) {
  if (!hasLookAhead(d, group)) return null;
  const left = d.estimate && leftOutText(d.estimate.left_out);
  const days = d.estimate?.days_left ?? 0;
  return (
    <section aria-label="Look ahead" className="min-w-0 rounded-card border border-line bg-card pb-2" data-testid="look-ahead">
      <h2 className="px-4 pt-3.5 font-heading text-md font-semibold">Look ahead</h2>
      <div className="px-4 pb-2.5 pt-1">
        <p className="text-xs text-muted">Expected {by}</p>
        <p className="font-heading text-xl font-semibold tabular-nums" data-testid="expected-end">
          {expectedText(d)}
        </p>
        {d.usual_month_cents != null && (
          <p className="text-xs text-muted" data-testid="usual-month">
            Usual month: {formatMoney(d.usual_month_cents)}
          </p>
        )}
      </div>
      <div className="border-t border-line-subtle">
        <Part label={measure === "paid" ? "Paid so far" : "Spent so far"} cents={d.spent_cents} testid="part-spent" note={d.dated_later_cents > 0 ? `of which ${formatMoney(d.dated_later_cents)} is dated after today` : null} />
      </div>
      <div className="border-t border-line-subtle">
        <Part label="Known, still to come" cents={d.known.total_cents} testid="part-known" note={d.known.rows.length === 0 ? "Nothing planned for the rest of the month" : null} />
        {d.known.rows.length > 0 && <PlannedList rows={d.known.rows} today={d.today} here={here} />}
      </div>
      <div className="border-t border-line-subtle">
        {d.estimate ? (
          <Part label="Everyday spending, estimated" cents={d.estimate.cents} testid="part-everyday" note={`${basisText(d.estimate.months)}, for ${days === 1 ? "1 day" : `${days} days`} left`} />
        ) : (
          <p className="px-4 py-2 text-xs text-muted" data-testid="no-estimate">
            No estimate of everyday spending yet: it needs 2 full months.
          </p>
        )}
      </div>
      {left && (
        <p className="break-words px-4 py-1 text-xs text-muted" data-testid="left-out">
          {left}
        </p>
      )}
      {unansweredLines(d.unanswered).map((u) => (
        <p key={u.groupId} className="break-words px-4 py-1 text-xs text-muted" data-testid="unanswered">
          {u.text}{" "}
          <Link to={`/g/${u.groupId}/recurring`} className="font-semibold text-primary">
            Check them
          </Link>
        </p>
      ))}
    </section>
  );
}
