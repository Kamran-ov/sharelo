import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { api, type GroupDetail, type GroupSummary } from "../api";
import Sheet from "../components/Sheet";
import { ErrorText, LoadFailure } from "../components/ui";
import { useOutbox } from "../lib/outbox";
import { useShoppingQueue } from "../lib/shoppingQueue";
import { signOut } from "../lib/push";

/** A guest's session is their only key; say so before throwing it away. */
export default function GuestSignOutSheet({ onClose }: { onClose: () => void }) {
  return (
    <Sheet title="Sign out" onClose={onClose}>
      <GuestSignOutBody onClose={onClose} />
    </Sheet>
  );
}

/** The sheet's content, also shown in the desktop groups overview's side panel (055). */
export function GuestSignOutBody({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [copied, setCopied] = useState<number | null>(null);
  const unsent = useOutbox().rows.length;
  const shopping = useShoppingQueue().rows.length;
  const [copyFailed, setCopyFailed] = useState<number | null>(null);
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/") });
  const details = useQueries({
    queries: (groups.data ?? []).map((g) => ({
      queryKey: ["group", String(g.id)],
      queryFn: () => api<GroupDetail>("GET", `/groups/${g.id}/`),
    })),
  });
  const logout = useMutation({
    mutationFn: signOut,
    onSuccess: () => {
      qc.clear();
      navigate("/login", { replace: true });
    },
  });
  const copy = async (g: GroupDetail) => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}/join/${g.share_token}`);
      setCopied(g.id);
      setCopyFailed(null);
    } catch {
      setCopyFailed(g.id);
    }
  };
  return (
      <div className="space-y-4">
        <p className="break-words font-medium">
          You will lose access on this device. Save the group link or create an account first.
        </p>
        {unsent > 0 && (
          <p className="break-words font-medium text-danger" data-testid="unsent">
            {unsent === 1 ? "1 expense is not sent yet and will be deleted." : `${unsent} expenses are not sent yet and will be deleted.`}
          </p>
        )}
        {shopping > 0 && (
          <p className="break-words font-medium text-danger" data-testid="unsent-shopping">
            {shopping === 1 ? "1 change to a shopping list is not sent yet and will be lost." : `${shopping} changes to shopping lists are not sent yet and will be lost.`}
          </p>
        )}
        {(groups.isError || details.some((d) => d.isError)) && (
          <LoadFailure
            label="your groups"
            error={groups.error ?? details.find((d) => d.isError)?.error}
            retrying={groups.isFetching || details.some((d) => d.isFetching)}
            onRetry={() => (groups.isError ? void groups.refetch() : details.filter((d) => d.isError).forEach((d) => void d.refetch()))}
          />
        )}
        {(groups.isPending || details.some((d) => d.isPending)) && <p className="text-muted">Loading your groups…</p>}
        <ul className="space-y-2">
          {details.map((d) =>
            d.data ? (
              <li key={d.data.id} className="flex items-center justify-between gap-2">
                <span className="min-w-0 break-words">{d.data.name}</span>
                <button type="button" className="min-h-11 shrink-0 rounded-md border border-line bg-card px-3 font-medium" onClick={() => copy(d.data)}>
                  {copyFailed === d.data.id ? "Could not copy" : copied === d.data.id ? "Copied" : "Copy link"}
                </button>
              </li>
            ) : null,
          )}
        </ul>
        <button type="button" className="min-h-11 w-full rounded-md bg-danger font-medium text-on-primary" onClick={() => logout.mutate()} disabled={logout.isPending}>
          {logout.isPending ? "Signing out…" : "Sign out anyway"}
        </button>
        {logout.isError && <ErrorText>Could not sign out: {logout.error instanceof Error ? logout.error.message : "try again"}.</ErrorText>}
        <button type="button" className="min-h-11 w-full rounded-md border border-line bg-card font-medium" onClick={onClose}>
          Cancel
        </button>
      </div>
  );
}
