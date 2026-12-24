import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type GroupDetail, type ShopRule } from "../api";
import { bankRowsKey } from "../pages/useBankImport";

/** Ticket 064: the shops an import puts straight into Skipped, beside the shop rules they share a table with. */
export default function AlwaysSkipped({ group, rules }: { group: GroupDetail; rules: ShopRule[] }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<{ id: number; text: string } | null>(null);
  const skipped = rules.filter((r) => r.action === "skip");
  const stop = async (rule: ShopRule) => {
    setBusy(rule.id);
    setError(null);
    try {
      await api("DELETE", `/groups/${group.id}/shop-rules/${rule.id}/`);
      await Promise.all([qc.invalidateQueries({ queryKey: ["shop-rules", group.id] }), qc.invalidateQueries({ queryKey: bankRowsKey(group.id) })]);
    } catch (e) {
      setError({ id: rule.id, text: e instanceof ApiError ? e.detail || e.code : "Something went wrong" });
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="space-y-2" data-testid="always-skipped">
      <h3 className="font-heading text-md font-semibold">Always skipped shops</h3>
      <p className="text-sm text-muted">
        {skipped.length > 0
          ? "Bank rows from these shops go straight to Skipped, for everyone in this group. Rows already skipped stay there."
          : "None. In a bank review, choose Skip and tick Remember to skip a shop every time."}
      </p>
      <ul className="space-y-2">
        {skipped.map((r) => (
          <li key={r.id} data-testid="skipped-shop">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 break-words font-medium">{r.match_text}</span>
              <button type="button" className="min-h-11 px-2 text-primary disabled:opacity-50" disabled={busy === r.id} aria-label={`Stop skipping ${r.match_text}`} onClick={() => void stop(r)}>
                Stop skipping
              </button>
            </div>
            {error?.id === r.id && (
              <p role="alert" className="break-words text-sm text-danger">
                {error.text}
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
