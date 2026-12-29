// Ticket 081: reading a trip and saving its dates and budgets, for the card and the settings.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type GroupDetail } from "../api";
import { centsToInput } from "../lib/money";
import { changes, draftOf, ERRORS, tripPath, type Trip, type TripDraft } from "../lib/trip";
import { groupKey } from "./GroupShell";

export const tripKey = (groupId: number) => ["trip", groupId] as const;

export function useTrip(group: Pick<GroupDetail, "id" | "kind">) {
  return useQuery({
    queryKey: tripKey(group.id),
    queryFn: () => api<Trip>("GET", tripPath(group.id)),
    enabled: group.kind === "trip",
    retry: false,
  });
}

const errorText = (e: unknown) => (e instanceof ApiError ? (ERRORS[e.code] ?? (e.detail || e.code)) : "Could not save");

export function useTripForm(group: GroupDetail, trip: Trip, onDone: () => void) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<TripDraft>(() => draftOf(trip, centsToInput)); // money-input: fills the budget fields
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    const requests = changes(trip, draft, group.id);
    if (typeof requests === "string") return setError(requests);
    setSaving(true);
    setError(null);
    try {
      for (const r of requests) await api(r.method, r.path, r.body);
      onDone();
    } catch (e) {
      setError(errorText(e));
    } finally {
      // Also after a refusal: what was stored before it is shown, and Save compares with that.
      await Promise.all([qc.invalidateQueries({ queryKey: tripKey(group.id) }), qc.invalidateQueries({ queryKey: groupKey(String(group.id)) })]);
      setSaving(false);
    }
  };
  return { draft, set: (patch: Partial<TripDraft>) => setDraft((d) => ({ ...d, ...patch })), error, saving, save };
}
