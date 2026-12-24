import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError } from "../api";
import type { FoundPayments } from "../lib/subscriptions";
import { useReport } from "./useInsightsData";

const errorText = (e: unknown) => (e instanceof ApiError ? e.detail || e.code : "Something went wrong");

/**
 * Found and tracked payments of a group (066), shared by the phone and the desktop. The yearly
 * total is the group's `by=subscriptions` report, the very number Insights reads.
 */
export function useSubscriptions(groupId: number) {
  const qc = useQueryClient();
  const base = `/groups/${groupId}/subscriptions/`;
  const found = useQuery({ queryKey: ["found-payments", groupId], queryFn: () => api<FoundPayments>("GET", base) });
  const total = useReport(`/groups/${groupId}/analytics/`, { by: "subscriptions" });
  const [busy, setBusy] = useState(false);
  /** `key` names the row the message belongs to. */
  const [error, setError] = useState<{ key: string; text: string } | null>(null);

  const refresh = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ["found-payments", groupId] }),
      qc.invalidateQueries({ queryKey: ["insights"] }), // every subscriptions total, Home's too
    ]);

  const act = async (key: string, run: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await run();
    } catch (e) {
      setError({ key, text: errorText(e) });
    } finally {
      // Also after a refusal: `suggestion_gone` means the list on the screen is old.
      await refresh();
      setBusy(false);
    }
  };

  return {
    found,
    total,
    busy,
    error,
    refresh,
    answer: (expense: number, action: "track" | "dismiss") => act(`s${expense}`, () => api("POST", base, { expense, action })),
    stop: (id: number) => act(`t${id}`, () => api("POST", `${base}${id}/dismiss`)),
    suggestAgain: (id: number) => act(`d${id}`, () => api("DELETE", `${base}${id}/`)),
  };
}

export type Subscriptions = ReturnType<typeof useSubscriptions>;
