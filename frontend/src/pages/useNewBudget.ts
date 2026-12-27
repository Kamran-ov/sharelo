// Ticket 071: adding a budget, one submit for the phone and the desktop form.
import { useState, type FormEvent } from "react";

import { api, ApiError, type GroupDetail } from "../api";
import { AMOUNT_HINT, budgetBody, EMPTY_DRAFT, type BudgetDraft } from "../lib/budgets";

export const ERRORS: Record<string, string> = {
  budget_exists: "That category already has a budget.",
  invalid_amount: "Enter an amount above zero.",
  invalid_category: "Pick a category.",
};

export const budgetError = (e: unknown) => (e instanceof ApiError ? (ERRORS[e.code] ?? (e.detail || e.code)) : "Could not save");

export function useNewBudget(group: GroupDetail, onDone: () => Promise<unknown>) {
  const [draft, setDraft] = useState<BudgetDraft>(EMPTY_DRAFT);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const body = budgetBody(draft);
    if (body === null) return setError(AMOUNT_HINT);
    setSaving(true);
    setError(null);
    try {
      await api("POST", `/groups/${group.id}/budgets/`, body);
      setDraft(EMPTY_DRAFT);
      await onDone();
    } catch (err) {
      setError(budgetError(err));
    } finally {
      setSaving(false);
    }
  };
  return { draft, setDraft, error, saving, submit };
}
