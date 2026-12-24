import { PersonFilter, UnknownPerson } from "../components/PersonFilter";
import type { Filters } from "../lib/expenseFilters";
import { budgetsHiddenText, lensListLink, type Lens } from "../lib/people";
import type { InsightsState } from "./useInsightsData";

/** The person and Spent | Paid controls of the Overview, with the notice for an unknown person. */
export function InsightsControls({ state }: { state: InsightsState }) {
  return (
    <>
      <PersonFilter people={state.people} lens={state.lens} onPerson={state.setPerson} onMeasure={state.setMeasure} />
      {state.unknown && <UnknownPerson />}
    </>
  );
}

export function BudgetsHidden({ lens }: { lens: Lens }) {
  return (
    <p className="rounded-card border border-line bg-card px-4 py-3 text-sm text-muted" data-testid="budgets-hidden">
      {budgetsHiddenText(lens)}
    </p>
  );
}

/** Top shops read the main group only, so the list is that group's rows on the Home list. */
export function shopListLink(lens: Lens, mainGroupId: number, row: { merchant?: string; label: string }, range: { from: string; to: string }): string {
  const extra: Partial<Filters> = { merchant: row.merchant, shop: row.label };
  return lensListLink(lens, { scope: "home", groupId: mainGroupId, mainGroupId, range, group: mainGroupId, extra });
}
