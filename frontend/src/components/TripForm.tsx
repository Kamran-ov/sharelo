// Ticket 081: a trip's dates and budgets in one form: a sheet on the phone, a panel on the desktop.
import type { FormEvent } from "react";

import type { GroupDetail } from "../api";
import { useTripForm } from "../pages/useTrip";
import type { Trip } from "../lib/trip";
import { CheckRow } from "./BudgetFields";
import { NeedsInternet, useNeedsInternet } from "./Offline";
import { Button, ErrorText, INPUT } from "./ui";
import { Frame } from "./Waiting";

export const SHARE_LABEL = "Show it to everyone in this group";

export default function TripForm({ group, trip, onClose }: { group: GroupDetail; trip: Trip; onClose: () => void }) {
  const form = useTripForm(group, trip, onClose);
  const { draft: d, set } = form;
  const blocked = useNeedsInternet() !== null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!form.saving && !blocked) void form.save();
  };
  const amount = (label: string, key: "group" | "mine", hint: string) => (
    <label className="block">
      <span className="text-sm text-muted">
        {label} ({group.currency})
      </span>
      <input aria-label={label} inputMode="decimal" className={INPUT} value={d[key]} onChange={(e) => set({ [key]: e.target.value })} />
      <span className="mt-1 block text-xs text-muted">{hint}</span>
    </label>
  );
  return (
    <Frame title="Trip dates and budget" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4" data-testid="trip-form">
        <NeedsInternet what="Changing the trip" />
        <div className="grid grid-cols-2 gap-3">
          <label className="block min-w-0">
            <span className="text-sm text-muted">First day</span>
            <input type="date" className={INPUT} value={d.start} onChange={(e) => set({ start: e.target.value })} />
          </label>
          <label className="block min-w-0">
            <span className="text-sm text-muted">Last day</span>
            <input type="date" className={INPUT} value={d.end} min={d.start || undefined} onChange={(e) => set({ end: e.target.value })} />
          </label>
        </div>
        {!group.is_solo && amount("Budget for everyone", "group", "The whole trip, everybody together. Everyone in this group sees it and can change it.")}
        {amount(group.is_solo ? "Budget" : "Budget for me", "mine", group.is_solo ? "The whole trip. Only you see it." : "Only my share of the expenses counts.")}
        {!group.is_solo && d.mine.trim() !== "" && <CheckRow label={SHARE_LABEL} checked={d.visible} onChange={(visible) => set({ visible })} />}
        {!group.is_solo && d.mine.trim() !== "" && !d.visible && <p className="text-xs text-muted">Nobody else sees that you have one.</p>}
        {form.error && <ErrorText>{form.error}</ErrorText>}
        <Button type="submit" variant="primary" className="w-full" disabled={form.saving || blocked}>
          Save
        </Button>
      </form>
    </Frame>
  );
}
