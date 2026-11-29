import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, type CategoryNode, type GroupDetail } from "../api";
import { INPUT, LoadFailure, LoadingBlock } from "../components/ui";
import { formatCents, parseAmountForSubmit } from "../lib/money";
import { formatMoney } from "../lib/insights";
import { budgetsKey, type BudgetOut } from "./budgetQueries";

const ERRORS: Record<string, string> = {
  budget_exists: "That category already has a budget.",
  invalid_amount: "Enter an amount above zero.",
  invalid_category: "Pick a category.",
};

const message = (e: unknown) => (e instanceof ApiError ? (ERRORS[e.code] ?? (e.detail || e.code)) : "Could not save");

function AmountForm({ initial, label, submit, onCancel }: { initial: string; label: string; submit: (cents: number) => Promise<void>; onCancel?: () => void }) {
  const [text, setText] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      aria-label={label}
      onSubmit={async (e) => {
        e.preventDefault();
        const cents = parseAmountForSubmit(text);
        if (cents === null) return setError("Enter an amount like 400 or 400.00.");
        setSaving(true);
        try {
          setError(null);
          await submit(cents);
        } catch (err) {
          setError(message(err));
        } finally {
          setSaving(false);
        }
      }}
    >
      <label className="block min-w-0 flex-1">
        <span className="text-sm text-muted">Monthly limit</span>
        <input className={INPUT} inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} aria-label="Monthly limit" required />
      </label>
      <button type="submit" disabled={saving} className="min-h-11 rounded-md bg-primary px-4 font-semibold text-on-primary disabled:opacity-50">
        Save
      </button>
      {onCancel && (
        <button type="button" className="min-h-11 rounded-md border border-line bg-card px-4 font-medium" onClick={onCancel}>
          Cancel
        </button>
      )}
      {error && (
        <p role="alert" className="w-full break-words text-sm text-danger">
          {error}
        </p>
      )}
    </form>
  );
}

function AddBudget({ group, tree, onDone }: { group: GroupDetail; tree: CategoryNode[]; onDone: () => Promise<void> }) {
  const [category, setCategory] = useState("");
  return (
    <div className="space-y-2 rounded-md bg-sunken p-3">
      <select aria-label="Budget category" className="min-h-11 w-full rounded-md border border-line bg-card px-2" value={category} onChange={(e) => setCategory(e.target.value)}>
        <option value="">Pick a category</option>
        {tree.map((p) => (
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
      <AmountForm
        initial=""
        label="New budget"
        submit={async (cents) => {
          await api("POST", `/groups/${group.id}/budgets/`, { category: Number(category) || 0, amount_cents: cents });
          setCategory("");
          await onDone();
        }}
      />
    </div>
  );
}

/** Settings → Budgets; only on the main group, where budgets live (ticket 029). */
export default function BudgetSettings({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const tree = useQuery({ queryKey: ["categories"], queryFn: () => api<CategoryNode[]>("GET", "/categories/") });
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
      <p className="text-sm text-muted">A monthly limit per category: our shares, Home and linked trips. A change applies from this month on.</p>
      {list.isSuccess && list.data.length === 0 && !adding && <p className="text-sm text-muted">No budgets yet.</p>}
      <ul className="space-y-2">
        {list.data.map((b) => (
          <li key={b.id} data-testid="budget" className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 break-words">
                <span className="font-medium">{b.category_label}</span> · <span className="tabular-nums">{formatMoney(b.amount_cents)}</span> a month
              </span>
              <button type="button" className="min-h-11 px-2 text-primary" onClick={() => setEditing(b.id)}>
                Edit
              </button>
              <button type="button" className="min-h-11 px-2 text-danger" onClick={() => setConfirm(b.id)}>
                Delete
              </button>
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
              <AmountForm
                initial={formatCents(b.amount_cents)}
                label={`Edit budget ${b.category_label}`}
                onCancel={() => setEditing(null)}
                submit={async (cents) => {
                  await api("PATCH", `/groups/${group.id}/budgets/${b.id}/`, { amount_cents: cents });
                  setEditing(null);
                  await refresh();
                }}
              />
            )}
          </li>
        ))}
      </ul>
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
