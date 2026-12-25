import { useEffect, useState } from "react";

import { FoundFailure, canBecomeRule, NotRecurring, SuggestionActions, TrackedNotes, type FoundProps } from "../../components/FoundPayments";
import { ErrorText } from "../../components/ui";
import { localToday } from "../../lib/dates";
import { formatMoney } from "../../lib/money";
import { amountText, dayText, stopTrackingText, type PaymentSuggestion, type TrackedPayment } from "../../lib/subscriptions";
import DataTable, { type Column } from "../ui/DataTable";
import Dialog from "../ui/Dialog";

const ACTION = "min-h-8 whitespace-nowrap rounded-sm border border-line bg-card px-2 text-xs font-medium hover:bg-sunken disabled:opacity-50";

type Row = PaymentSuggestion | TrackedPayment;

/** Stopped: no next date and no yearly cost, as it is not in the total. */
const stopped = (r: Row) => "stopped" in r && r.stopped;

/** The columns both tables share; what differs is the last one. */
function paymentColumns<T extends Row>(currency: string, today: string): Column<T>[] {
  return [
    {
      id: "amount",
      header: "Amount",
      align: "end",
      width: "8rem",
      cell: (r) => (r.amount_cents === null ? "—" : amountText(r.amount_cents, r.currency, currency)),
      sortValue: (r) => r.group_amount_cents ?? 0,
    },
    { id: "frequency", header: "How often", width: "7rem", cell: (r) => r.frequency, sortValue: (r) => r.frequency },
    { id: "last", header: "Last", width: "9rem", cell: (r) => (r.last_date ? dayText(r.last_date, today) : "—"), sortValue: (r) => r.last_date ?? "" },
    { id: "next", header: "Next", width: "9rem", cell: (r) => (r.next_date && !stopped(r) ? dayText(r.next_date, today) : "—"), sortValue: (r) => r.next_date ?? "" },
    { id: "year", header: `Per year (${currency})`, align: "end", width: "9rem", cell: (r) => (stopped(r) ? "—" : formatMoney(r.per_year_cents)), sortValue: (r) => (stopped(r) ? 0 : r.per_year_cents) },
  ];
}

/** Found and tracked payments above the rules table (066); shown only when there are any. */
export default function FoundPaymentsTables({ subs, currency, onRule, highlight }: FoundProps & { highlight: string }) {
  const [asking, setAsking] = useState<TrackedPayment | null>(null);
  const today = localToday();
  const suggestions = subs.found.data?.suggestions ?? [];
  const tracked = subs.found.data?.tracked ?? [];

  const loaded = tracked.length;
  useEffect(() => {
    if (loaded > 0 && highlight.startsWith("#sub-")) document.getElementById(highlight.slice(1))?.scrollIntoView?.({ block: "center" });
  }, [highlight, loaded]);

  const found: Column<PaymentSuggestion>[] = [
    { id: "label", header: "Name", cell: (r) => <span className="break-words font-medium">{r.label}</span>, sortValue: (r) => r.label.toLocaleLowerCase() },
    ...paymentColumns<PaymentSuggestion>(currency, today),
    {
      id: "actions",
      header: "Actions",
      width: "24rem",
      cell: (r) => (
        <div className="py-1" onClick={(e) => e.stopPropagation()}>
          <SuggestionActions row={r} subs={subs} currency={currency} onRule={onRule} compact />
        </div>
      ),
    },
  ];
  const followed: Column<TrackedPayment>[] = [
    {
      id: "label",
      header: "Name",
      cell: (r) => (
        <div id={`sub-${r.id}`} data-highlight={highlight === `#sub-${r.id}` ? "true" : "false"} className={highlight === `#sub-${r.id}` ? "rounded-sm bg-highlight-soft p-1" : "py-1"}>
          <span className="break-words font-medium">{r.label}</span>
          <TrackedNotes row={r} currency={currency} />
        </div>
      ),
      sortValue: (r) => r.label.toLocaleLowerCase(),
    },
    ...paymentColumns<TrackedPayment>(currency, today),
    {
      id: "actions",
      header: "Actions",
      width: "16rem",
      cell: (r) => {
        const draft = canBecomeRule(r);
        return (
          <div className="flex flex-wrap gap-1 py-1" onClick={(e) => e.stopPropagation()}>
            {draft && (
              <button type="button" className={ACTION} disabled={subs.busy} aria-label={`Create recurring rule for ${r.label}`} onClick={() => onRule(draft, { from_tracked: r.id }, r.by_bank)}>
                Create recurring rule
              </button>
            )}
            <button type="button" className={ACTION} disabled={subs.busy} aria-label={`Stop tracking ${r.label}`} onClick={() => setAsking(r)}>
              Stop tracking
            </button>
            {subs.error?.key === `t${r.id}` && <ErrorText className="text-xs">{subs.error.text}</ErrorText>}
          </div>
        );
      },
    },
  ];

  return (
    <>
      <FoundFailure subs={subs} />
      {suggestions.length > 0 && (
        <section aria-label="Found in your expenses" className="space-y-2">
          <h2 className="font-heading text-md font-semibold">Found in your expenses</h2>
          <DataTable label="Found in your expenses" rows={suggestions} rowKey={(r) => r.expense} columns={found} rowLabel={(r) => r.label} />
        </section>
      )}
      {tracked.length > 0 && (
        <section aria-label="Tracked" className="space-y-2">
          <h2 className="font-heading text-md font-semibold">Tracked</h2>
          <DataTable label="Tracked" rows={tracked} rowKey={(r) => r.id} columns={followed} rowLabel={(r) => r.label} />
        </section>
      )}
      {asking && (
        <Dialog
          title="Stop tracking?"
          confirmLabel="Stop"
          busy={subs.busy}
          onCancel={() => setAsking(null)}
          onConfirm={() => {
            const { id } = asking;
            setAsking(null);
            void subs.stop(id);
          }}
        >
          {stopTrackingText(asking.label)}
        </Dialog>
      )}
    </>
  );
}

export { NotRecurring };
