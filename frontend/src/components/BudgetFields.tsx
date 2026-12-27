// Ticket 071: the fields of a new budget, the same on the phone and on the desktop: category, for
// whom, period, limit with a suggestion, and the two switches that belong to one choice only.
import { useState } from "react";

import { api, ApiError, type CategoryNode, type GroupDetail } from "../api";
import { limitLabel, suggestionText, type BudgetDraft, type BudgetSuggestion } from "../lib/budgets";
import { pickerTree } from "../lib/categories";
import { centsToInput, formatMoney } from "../lib/money";
import { ErrorText, INPUT } from "./ui";

export function CheckRow({ label, checked, onChange, disabled }: { label: string; checked: boolean; onChange: (on: boolean) => void; disabled?: boolean }) {
  return (
    <label className="flex min-h-11 items-center gap-2 text-sm">
      <input type="checkbox" className="size-5 shrink-0" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

export const CARRY_LABEL = "Carry over what is left or overspent";
export const visibleLabel = (group: Pick<GroupDetail, "name">) => `Others in ${group.name} can see it`;

export default function BudgetFields({ group, tree, draft, onChange, wide = false }: { wide?: boolean; group: GroupDetail; tree: CategoryNode[]; draft: BudgetDraft; onChange: (d: BudgetDraft) => void }) {
  const [found, setFound] = useState<BudgetSuggestion | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Another category, person or period is another question: the old answer goes away.
  const change = (patch: Partial<BudgetDraft>) => {
    if ("category" in patch || "who" in patch || "period" in patch) {
      setFound(null);
      setError(null);
    }
    onChange({ ...draft, ...patch });
  };
  const suggest = async () => {
    setAsking(true);
    setError(null);
    try {
      const query = new URLSearchParams({ category: draft.category, person: draft.who, period: draft.period });
      setFound(await api<BudgetSuggestion>("GET", `/groups/${group.id}/budgets/suggestion/?${query.toString()}`));
    } catch (e) {
      setError(e instanceof ApiError ? e.detail || e.code : "Could not load a suggestion");
    } finally {
      setAsking(false);
    }
  };
  const fill = (cents: number) => change({ amount: centsToInput(cents) }); // money-input: fills the limit field
  const label = limitLabel(draft.period);
  const text = found && suggestionText(found, draft.period);
  return (
    <div className="space-y-3">
      <div className={`grid gap-3 ${wide ? "grid-cols-4" : ""}`}>
        <label className="block min-w-0">
          <span className="text-sm text-muted">Category</span>
          <select aria-label="Budget category" className={INPUT} value={draft.category} onChange={(e) => change({ category: e.target.value })}>
            <option value="">Pick a category</option>
            {pickerTree(tree).map((p) => (
              <optgroup key={p.id} label={p.name}>
                <option value={p.id}>{p.name} (all)</option>
                {p.children.map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
        {!group.is_solo && (
          <label className="block min-w-0">
            <span className="text-sm text-muted">For</span>
            <select aria-label="For" className={INPUT} value={draft.who} onChange={(e) => change({ who: e.target.value as BudgetDraft["who"] })}>
              <option value="group">Everyone</option>
              <option value="me">Only me</option>
            </select>
          </label>
        )}
        <label className="block min-w-0">
          <span className="text-sm text-muted">Period</span>
          <select aria-label="Period" className={INPUT} value={draft.period} onChange={(e) => change({ period: e.target.value as BudgetDraft["period"] })}>
            <option value="monthly">Every month</option>
            <option value="yearly">Every year</option>
          </select>
        </label>
        <div className="min-w-0">
          <label className="block">
            <span className="text-sm text-muted">{label}</span>
            <input aria-label={label} inputMode="decimal" className={INPUT} value={draft.amount} onChange={(e) => change({ amount: e.target.value })} required />
          </label>
        </div>
      </div>
      <button type="button" className="min-h-11 text-sm font-semibold text-primary disabled:opacity-50" disabled={asking || draft.category === ""} onClick={() => void suggest()}>
        Suggest a limit
      </button>
      {error && <ErrorText>{error}</ErrorText>}
      {text && (
        <div className="space-y-1.5 rounded-md border border-line bg-card p-3 text-sm" data-testid="budget-suggestion" aria-live="polite">
          <p>{text.headline}</p>
          {text.months && <p className="text-xs tabular-nums text-muted">{text.months}</p>}
          {text.note && <p className="text-xs text-muted">{text.note}</p>}
          {text.cents !== null && (
            <button type="button" className="min-h-11 rounded-md border border-line bg-card px-3 font-semibold text-primary" onClick={() => fill(text.cents as number)}>
              Use {formatMoney(text.cents)}
            </button>
          )}
        </div>
      )}
      {draft.period === "monthly" && <CheckRow label={CARRY_LABEL} checked={draft.carryOver} onChange={(carryOver) => change({ carryOver })} />}
      {draft.who === "me" && <CheckRow label={visibleLabel(group)} checked={draft.visible} onChange={(on) => change({ visible: on })} />}
    </div>
  );
}
