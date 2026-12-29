// Ticket 080: "Next 30 days" on the Recurring page, both layouts. Whole amounts of the group, like
// the yearly total above it.
import { useQuery } from "@tanstack/react-query";

import { api } from "../api";
import type { Upcoming } from "../lib/lookAhead";
import { formatMoney } from "../lib/money";
import { PlannedList } from "./LookAhead";
import { QueryState } from "./ui";

export default function NextPayments({ groupId, className = "" }: { groupId: number; className?: string }) {
  const path = `/groups/${groupId}/recurring/upcoming/`;
  // Under "insights", so a changed rule or an answered payment refreshes it with every total.
  const query = useQuery({ queryKey: ["insights", path], queryFn: () => api<Upcoming>("GET", path) });
  return (
    <QueryState query={query} label="the next 30 days" loading={null}>
      {(d) => {
        const none = d.rows.length === 0; // load-state: QueryState has answered
        return (
        <section aria-label="Next 30 days" className={`rounded-card border border-line bg-card pb-1 ${className}`} data-testid="next-payments">
          <div className="flex items-baseline justify-between gap-2 px-4 py-3">
            <h2 className="font-heading text-md font-semibold">Next 30 days</h2>
            <b className="tabular-nums" data-testid="next-payments-total">
              {formatMoney(d.total_cents)}
            </b>
          </div>
          {none ? <p className="border-t border-line-subtle px-4 py-2.5 text-sm text-muted">No known payments.</p> : <PlannedList rows={d.rows} today={d.today} here={groupId} />}
        </section>
        );
      }}
    </QueryState>
  );
}
