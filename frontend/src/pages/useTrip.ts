// Ticket 081: reading a trip and saving its dates and budgets, for the card and the settings.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type GroupDetail } from "../api";
import { centsToInput } from "../lib/money";
import { changes, checkDraft, draftOf, ERRORS, fieldOf, offerOf, tripPath, type FieldErrors, type Offer, type Trip, type TripDraft, type TripField } from "../lib/trip";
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

export const errorText = (e: unknown) => (e instanceof ApiError ? (ERRORS[e.code] ?? (e.detail || e.code)) : "Could not save");

const DATES: TripField[] = ["start", "end"];

/** The five trip fields as typed, and the message under each, for the settings and for a new group. */
export function useTripDraft(first: () => TripDraft, offer: Offer) {
  const [draft, setDraft] = useState<TripDraft>(first);
  const [errors, setErrors] = useState<FieldErrors>({});
  const set = (patch: Partial<TripDraft>) => {
    setDraft((d) => ({ ...d, ...patch }));
    // A message goes with the value it was about; the two dates are judged together.
    const changed = DATES.some((f) => f in patch) ? DATES : (Object.keys(patch) as TripField[]);
    setErrors((e) => Object.fromEntries(Object.entries(e).filter(([f]) => !changed.includes(f as TripField))));
  };
  const check = () => {
    const found = checkDraft(draft, offer);
    setErrors(found.errors);
    return found.values;
  };
  return { draft, set, errors, setErrors, check, offer };
}

export type TripDraftState = ReturnType<typeof useTripDraft>;

export function useTripForm(group: GroupDetail, trip: Trip, onDone: () => void) {
  const qc = useQueryClient();
  const fields = useTripDraft(() => draftOf(trip, centsToInput), offerOf(group, trip)); // money-input: fills the budget fields
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const save = async () => {
    const values = fields.check();
    setError(null);
    if (!values) return;
    setSaving(true);
    try {
      for (const r of changes(trip, values, group.id)) await api(r.method, r.path, r.body);
      onDone();
    } catch (e) {
      const field = e instanceof ApiError ? fieldOf(e.code, e.data) : null;
      if (field && field !== "kind") fields.setErrors({ [field]: errorText(e) });
      else setError(errorText(e));
    } finally {
      // Also after a refusal: what was stored before it is shown, and Save compares with that.
      await Promise.all([qc.invalidateQueries({ queryKey: tripKey(group.id) }), qc.invalidateQueries({ queryKey: groupKey(String(group.id)) })]);
      setSaving(false);
    }
  };
  return { fields, error, saving, save };
}
