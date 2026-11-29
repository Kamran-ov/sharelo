import { ApiError, type Schemas } from "../api";

export type DeletePreview = Schemas["DeletePreview"];

export const CONFIRM_WORD = "delete";
export const CHANGE_INVALID_TEXT = "This link has expired or was already used.";

/** The API takes one new password; "type it twice" is a form check only (043 plan). */
export function passwordMismatch(next: string, again: string): boolean {
  return again.length > 0 && next !== again;
}

export function confirmWordTyped(text: string): boolean {
  return text.trim().toLowerCase() === CONFIRM_WORD;
}

export function deleteSummary(p: DeletePreview): string[] {
  const lines = p.solo_groups.map(
    (g) => `${g.name} (just you): deleted with its ${g.expense_count} ${g.expense_count === 1 ? "expense" : "expenses"}`,
  );
  if (p.shared_group_count > 0) {
    const n = p.shared_group_count;
    lines.push(`You stay in ${n} shared ${n === 1 ? "group" : "groups"} as a former member; their balances don't change.`);
  }
  return lines;
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.detail || e.code;
  return e instanceof Error ? e.message : "Something went wrong.";
}

// A one-shot message for the sign-in page. In memory, not router state: setting the signed-out
// /api/me body makes RequireAccess redirect to /login on its own, which drops any state.
let pendingNotice: string | null = null;

export function setLoginNotice(text: string): void {
  pendingNotice = text;
}

/** Read during render (StrictMode may run it twice); cleared by `clearLoginNotice` on mount. */
export function peekLoginNotice(): string | null {
  return pendingNotice;
}

export function clearLoginNotice(): void {
  pendingNotice = null;
}
