// Ticket 060: a money-in row (refund) noted against the purchase it belongs to. The server's
// `link-targets` lists exactly what `link` accepts; nothing is created, balances do not move.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type GroupDetail, type ReviewRow, type Schemas } from "../api";
import Sheet from "../components/Sheet";
import { Button, QueryState } from "../components/ui";
import Dialog from "../desktop/ui/Dialog";
import { dayMonth } from "../lib/bankImport";
import { formatMoney } from "../lib/money";

type Target = Schemas["RefundTarget"];

export default function RefundLinkSheet({
  group,
  row,
  desktop = false,
  onClose,
  onLinked,
}: {
  group: GroupDetail;
  row: ReviewRow;
  desktop?: boolean;
  onClose: () => void;
  onLinked: (line: string) => void | Promise<void>;
}) {
  const targets = useQuery({
    queryKey: ["bank-link-targets", group.id, row.id],
    queryFn: () => api<Target[]>("GET", `/groups/${group.id}/bank-rows/${row.id}/link-targets`),
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const link = async (t: Target) => {
    setBusy(true);
    setError(null);
    try {
      await api("POST", `/groups/${group.id}/bank-rows/${row.id}/link`, { expense: t.id });
      await onLinked(`Refund linked to ${t.description}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail || e.code : "Could not link");
    } finally {
      setBusy(false);
    }
  };

  const title = `Link ${formatMoney(row.amount_cents)} ${row.currency} back`;
  const body = (
    <div className="space-y-3" data-testid="refund-targets">
      <p className="text-sm text-muted">Expenses you paid, at least this size, up to 90 days before {dayMonth(row.date)}. Linking creates nothing and changes no balance.</p>
      <QueryState query={targets} label="the expenses" empty={(rows) => rows.length === 0} emptyText="No expense fits: skip this row instead.">
        {(rows) => (
          <ul className="space-y-2">
            {rows.map((t) => (
              <li key={t.id} className="flex items-center justify-between gap-2 rounded-md border border-line bg-card p-2">
                <span className="min-w-0 break-words text-sm">
                  {t.description} · {dayMonth(t.date)} · {formatMoney(t.amount_cents)} {t.currency}
                </span>
                <Button disabled={busy} onClick={() => void link(t)}>
                  Link
                </Button>
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      {error && (
        <p role="alert" className="break-words text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  );
  return desktop ? (
    <Dialog title={title} onCancel={onClose}>
      {body}
    </Dialog>
  ) : (
    <Sheet title={title} onClose={onClose}>
      {body}
    </Sheet>
  );
}
