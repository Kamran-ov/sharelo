import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, ApiError, type CategoryNode, type GroupDetail } from "../api";
import BudgetFields, { CARRY_LABEL, CheckRow, visibleLabel } from "../components/BudgetFields";
import { ErrorText, INPUT, LoadFailure, LoadingBlock } from "../components/ui";
import { AMOUNT_HINT, BUDGETS_INTRO, budgetNotes, budgetSections, limitLabel, perPeriod } from "../lib/budgets";
import { centsToInput, formatMoney, parseAmountForSubmit } from "../lib/money";
import { budgetsKey, type BudgetOut } from "./budgetQueries";
import { budgetError, useNewBudget } from "./useNewBudget";
import { useCategories } from "../lib/categories";

/** Limit and switches of one budget. Only what changed is sent, so a partner's change of the other
 *  field at the same time survives. */
function EditBudget({ group, budget, onClose, onSaved }: { group: GroupDetail; budget: BudgetOut; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const [text, setText] = useState(centsToInput(budget.amount_cents));
  const [carry, setCarry] = useState(budget.carry_over);
  const [visible, setVisible] = useState(budget.visible_to_others);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const label = limitLabel(budget.period);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    const cents = parseAmountForSubmit(text);
    if (cents === null) return setError(AMOUNT_HINT);
    const body = {
      ...(cents === budget.amount_cents ? {} : { amount_cents: cents }),
      ...(carry === budget.carry_over ? {} : { carry_over: carry }),
      ...(visible === budget.visible_to_others ? {} : { visible_to_others: visible }),
    };
    if (Object.keys(body).length === 0) return onClose(); // load-state: nothing was changed in the form
    setSaving(true);
    setError(null);
    try {
      await api("PATCH", `/groups/${group.id}/budgets/${budget.id}/`, body);
      onClose();
      await onSaved();
    } catch (err) {
      setError(budgetError(err));
    } finally {
      setSaving(false);
    }
  };
  return (
    <form className="space-y-2 rounded-md bg-sunken p-3" aria-label={`Edit budget ${budget.category_label}`} onSubmit={save}>
      <label className="block">
        <span className="text-sm text-muted">{label}</span>
        <input className={INPUT} inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} aria-label={label} required />
      </label>
      {budget.period !== "yearly" && <CheckRow label={CARRY_LABEL} checked={!!carry} onChange={setCarry} />}
      {budget.mine && <CheckRow label={visibleLabel(group)} checked={!!visible} onChange={setVisible} />}
      {error && <ErrorText>{error}</ErrorText>}
      <div className="flex gap-2">
        <button type="submit" disabled={saving} className="min-h-11 rounded-md bg-primary px-4 font-semibold text-on-primary disabled:opacity-50">
          Save
        </button>
        <button type="button" className="min-h-11 rounded-md border border-line bg-card px-4 font-medium" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function AddBudget({ group, tree, onDone }: { group: GroupDetail; tree: CategoryNode[]; onDone: () => Promise<void> }) {
  const form = useNewBudget(group, onDone);
  return (
    <form className="space-y-3 rounded-md bg-sunken p-3" aria-label="New budget" onSubmit={form.submit}>
      <BudgetFields group={group} tree={tree} draft={form.draft} onChange={form.setDraft} />
      {form.error && <ErrorText>{form.error}</ErrorText>}
      <button type="submit" disabled={form.saving} className="min-h-11 rounded-md bg-primary px-4 font-semibold text-on-primary disabled:opacity-50">
        Save
      </button>
    </form>
  );
}

/** Settings → Budgets; only on the main group, where budgets live (ticket 029). */
export default function BudgetSettings({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const tree = useCategories(group.id);
  const list = useQuery({ queryKey: [...budgetsKey(group.id), "list"], queryFn: () => api<BudgetOut[]>("GET", `/groups/${group.id}/budgets/`) });
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const [removeError, setRemoveError] = useState<{ id: number; text: string } | null>(null);
  const [removing, setRemoving] = useState(false);
  if (list.isError || tree.isError) {
    const failed = [list, tree].filter((q) => q.isError);
    return <LoadFailure label="budgets" error={failed[0].error} retrying={failed.some((q) => q.isFetching)} onRetry={() => failed.forEach((q) => void q.refetch())} />;
  }
  if (!list.data || !tree.data) return <LoadingBlock label="budgets" />;
  const refresh = () => qc.invalidateQueries({ queryKey: budgetsKey(group.id) });
  const remove = async (id: number) => {
    setRemoving(true);
    setRemoveError(null);
    try {
      await api("DELETE", `/groups/${group.id}/budgets/${id}/`);
      setConfirm(null);
      await refresh();
    } catch (e) {
      setRemoveError({ id, text: e instanceof ApiError ? e.detail || e.code : "Could not delete" });
    } finally {
      setRemoving(false);
    }
  };
  return (
    <div className="space-y-2 rounded-card border border-line bg-card p-4" aria-label="Budgets" role="region">
      <h2 className="font-heading text-lg font-semibold">Budgets</h2>
      <p className="text-sm text-muted">{BUDGETS_INTRO}</p>
      {list.isSuccess && list.data.length === 0 && !adding && <p className="text-sm text-muted">No budgets yet.</p>}
      {budgetSections(list.data).map((part) => (
        <div key={part.key} className="space-y-1">
          {part.title && <h3 className="text-sm font-semibold text-muted">{part.title}</h3>}
          <ul className="space-y-2">
        {part.rows.map((b) => (
          <li key={b.id} data-testid="budget" className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 break-words">
                <span className="font-medium">{b.category_label}</span> · <span className="tabular-nums">{formatMoney(b.amount_cents)}</span> {perPeriod(b.period)}
                {budgetNotes(b) && <span className="block text-xs text-muted">{budgetNotes(b)}</span>}
              </span>
              {part.key !== "shared" && (
                <>
              <button type="button" className="min-h-11 px-2 text-primary" onClick={() => setEditing(b.id)}>
                Edit
              </button>
              <button type="button" className="min-h-11 px-2 text-danger" onClick={() => setConfirm(b.id)}>
                Delete
              </button>
                </>
              )}
            </div>
            {confirm === b.id && (
              <div role="alertdialog" aria-label="Confirm delete" className="flex items-center justify-between gap-2 rounded-md bg-danger-soft p-2 text-sm">
                <span>Delete the budget for {b.category_label}?</span>
                <span className="flex gap-2">
                  <button type="button" className="min-h-11 px-2" onClick={() => setConfirm(null)}>
                    Keep
                  </button>
                  <button type="button" disabled={removing} className="min-h-11 px-2 font-semibold text-danger disabled:opacity-50" onClick={() => void remove(b.id)}>
                    Delete it
                  </button>
                </span>
              </div>
            )}
            {removeError?.id === b.id && (
              <p role="alert" className="break-words text-sm text-danger">
                Could not delete: {removeError.text}
              </p>
            )}
            {editing === b.id && (
              <EditBudget group={group} budget={b} onClose={() => setEditing(null)} onSaved={refresh} />
            )}
          </li>
        ))}
          </ul>
        </div>
      ))}
      {adding ? (
        <AddBudget
          group={group}
          tree={tree.data}
          onDone={async () => {
            setAdding(false);
            await refresh();
          }}
        />
      ) : (
        <button type="button" className="min-h-11 w-full rounded-md border border-line bg-card font-medium" onClick={() => setAdding(true)}>
          Add budget
        </button>
      )}
    </div>
  );
}
