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
  compact = false,
}: {
  payment: PaymentLike;
  /** Split / Merge back only while the payment waits for a decision. */
  pending: boolean;
  busy: boolean;
  onSplit: () => void;
  onMerge: () => void;
  /** The desktop table's narrow cell: smaller controls, one amount per line, no wrapping. */
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const partsId = useId();
  const control = compact ? "min-h-8 whitespace-nowrap text-xs text-primary" : "min-h-11 px-2 text-primary";
  const tag = "whitespace-nowrap rounded-pill bg-highlight-soft px-2 text-xs font-medium text-ink";
  if (!payment.merged) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span data-testid="payment-part" className={tag}>
          {paymentLabel(payment)}
        </span>
        {pending && (
          <button type="button" data-testid="payment-merge" className={control} disabled={busy} onClick={onMerge}>
            Merge back
          </button>
        )}
      </div>
    );
  }
  return (
    <div data-testid="payment-merged" className="space-y-1 text-sm">
      <div className={compact ? "flex flex-col items-start" : "flex flex-wrap items-center gap-2"}>
        <span className={tag}>{paymentLabel(payment)}</span>
        <button type="button" data-testid="payment-toggle" aria-expanded={open} aria-controls={partsId} className={control} onClick={() => setOpen((o) => !o)}>
          {open ? "Hide parts" : "Show parts"}
        </button>
      </div>
      {open && (
        <div id={partsId} className={compact ? "space-y-1 rounded-sm bg-sunken p-1.5 text-xs" : "space-y-2 rounded-md bg-sunken p-2"}>
          <ul data-testid="payment-parts" className="space-y-1">
            {payment.parts.map((p) => (
              <li key={p.id} className={compact ? "whitespace-nowrap tabular-nums" : "flex justify-between gap-2"}>
                <span className="text-muted">Part {p.part}</span>
                {compact ? " " : null}
                <span>{partLine(p)}</span>
              </li>
            ))}
          </ul>
          {pending && (
            <button type="button" data-testid="payment-split" className={compact ? control : "min-h-11 text-primary"} disabled={busy} onClick={onSplit}>
              Split into {payment.parts.length} rows
            </button>
          )}
        </div>
      )}
    </div>
  );
}
