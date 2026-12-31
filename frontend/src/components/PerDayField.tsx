// Ticket 081: whether a trip counts this expense per day, the same field in both layouts.
import type { useExpenseForm } from "../pages/expenseForm";
import { SEG_TRACK, segItem } from "./ui";

const CHOICES = [
  [null, "Automatic"],
  [true, "Yes"],
  [false, "No"],
] as const;

export default function PerDayField({ form }: { form: ReturnType<typeof useExpenseForm> }) {
  if (!form.perDayShown) return null;
  const value = form.v.perDay ?? null;
  return (
    <div data-testid="per-day">
      <span className="text-sm text-muted">Count per day</span>
      <div className={SEG_TRACK} role="group" aria-label="Count per day">
        {CHOICES.map(([choice, label]) => (
          <button key={label} type="button" aria-pressed={value === choice} className={segItem(value === choice)} onClick={() => form.set({ perDay: choice })}>
            {label}
          </button>
        ))}
      </div>
      <p className="mt-1 text-xs text-muted">Automatic: no for flights, accommodation and everything dated before the trip.</p>
    </div>
  );
}
