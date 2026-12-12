import { useId, useState } from "react";

import { paymentLabel, partLine, type PaymentLike } from "../lib/bankImport";

/**
 * Ticket 061: a bank row that is one payment paid from several balances. Merged, it reads
 * "Paid from 2 balances" with the parts behind a toggle and a Split button; a part shown on its
 * own reads "part 1/2" with Merge back. Phone card and desktop table both use this one block.
 */
export default function PaymentParts({
  payment,
  pending,
  busy,
  onSplit,
  onMerge,
}: {
  payment: PaymentLike;
  /** Split / Merge back only while the payment waits for a decision. */
  pending: boolean;
  busy: boolean;
  onSplit: () => void;
  onMerge: () => void;
}) {
  const [open, setOpen] = useState(false);
  const partsId = useId();
  if (!payment.merged) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span data-testid="payment-part" className="rounded-pill bg-highlight-soft px-2 text-xs font-medium text-ink">
          {paymentLabel(payment)}
        </span>
        {pending && (
          <button type="button" data-testid="payment-merge" className="min-h-11 px-2 text-primary" disabled={busy} onClick={onMerge}>
            Merge back
          </button>
        )}
      </div>
    );
  }
  return (
    <div data-testid="payment-merged" className="space-y-1 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-pill bg-highlight-soft px-2 text-xs font-medium text-ink">{paymentLabel(payment)}</span>
        <button type="button" data-testid="payment-toggle" aria-expanded={open} aria-controls={partsId} className="min-h-11 px-2 text-primary" onClick={() => setOpen((o) => !o)}>
          {open ? "Hide parts" : "Show parts"}
        </button>
      </div>
      {open && (
        <div id={partsId} className="space-y-2 rounded-md bg-sunken p-2">
          <ul data-testid="payment-parts" className="space-y-1">
            {payment.parts.map((p) => (
              <li key={p.id} className="flex justify-between gap-2">
                <span className="text-muted">Part {p.part}</span>
                <span>{partLine(p)}</span>
              </li>
            ))}
          </ul>
          {pending && (
            <button type="button" data-testid="payment-split" className="min-h-11 text-primary" disabled={busy} onClick={onSplit}>
              Split into {payment.parts.length} rows
            </button>
          )}
        </div>
      )}
    </div>
  );
}
