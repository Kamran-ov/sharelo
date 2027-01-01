// Ticket 081, 091: a trip's dates and budgets, the same fields in the settings and on a new group.
import { useId, type ReactNode } from "react";

import type { TripField } from "../lib/trip";
import type { TripDraftState } from "../pages/useTrip";
import { CheckRow } from "./BudgetFields";
import { ErrorText, INPUT } from "./ui";

export const SHARE_LABEL = "Show it to everyone in this group";

export default function TripFields({ form, currency }: { form: TripDraftState; currency: string }) {
  const { draft: d, set, errors, check, offer } = form;
  const id = useId();
  const marks = (field: TripField) => ({ "aria-invalid": errors[field] ? true : undefined, "aria-describedby": errors[field] ? `${id}-${field}` : undefined });
  // Outside the label, or the message would become a part of the field's name.
  const withError = (field: TripField, children: ReactNode) => (
    <div className="min-w-0" data-testid={`trip-field-${field}`}>
      {children}
      {errors[field] && (
        <ErrorText id={`${id}-${field}`} className="mt-1">
          {errors[field]}
        </ErrorText>
      )}
    </div>
  );
  const amount = (label: string, field: "group" | "mine", hint: string) =>
    withError(
      field,
      <label className="block">
        <span className="text-sm text-muted">
          {label} ({currency})
        </span>
        <input aria-label={label} inputMode="decimal" className={INPUT} value={d[field]} onChange={(e) => set({ [field]: e.target.value })} {...marks(field)} />
        <span className="mt-1 block text-xs text-muted">{hint}</span>
      </label>,
    );
  const mine = d.mine.trim() !== "";
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        {withError(
          "start",
          <label className="block min-w-0">
            <span className="text-sm text-muted">First day</span>
            <input type="date" className={INPUT} value={d.start} onChange={(e) => set({ start: e.target.value })} {...marks("start")} />
          </label>,
        )}
        {withError(
          "end",
          <label className="block min-w-0">
            <span className="text-sm text-muted">Last day</span>
            <input
              type="date"
              className={INPUT}
              value={d.end}
              min={d.start || undefined}
              onChange={(e) => set({ end: e.target.value })}
              onInvalid={(e) => {
                // `min` is for the calendar. The browser would stop the form with a bubble of its own.
                if (!e.currentTarget.validity.rangeUnderflow) return;
                e.preventDefault();
                check();
              }}
              {...marks("end")}
            />
          </label>,
        )}
      </div>
      {offer.everyone && amount("Budget for everyone", "group", "The whole trip, everybody together. Everyone in this group sees it and can change it.")}
      {amount(offer.sharing ? "Budget for me" : "Budget", "mine", offer.sharing ? "Only my share of the expenses counts." : "The whole trip. Only you see it.")}
      {offer.sharing && mine && <CheckRow label={SHARE_LABEL} checked={d.visible} onChange={(visible) => set({ visible })} />}
      {offer.sharing && mine && !d.visible && <p className="text-xs text-muted">Nobody else sees that you have one.</p>}
    </>
  );
}
