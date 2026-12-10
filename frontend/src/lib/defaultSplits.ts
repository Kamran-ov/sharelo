import type { CategoryDefaults } from "../api";

// The default split per category (012), shared by the phone Settings list and the desktop
// Categories table (055) so both send the same `PUT category-defaults/` body.

export type Choice = "none" | "half" | "personal" | "all_other" | "custom" | "kept";

export const LABELS: [Choice, string][] = [
  ["none", "No default"],
  ["half", "50/50"],
  ["personal", "Only me"],
  ["all_other", "All the other"],
  ["custom", "Custom %"],
];

export function choiceOf(d: CategoryDefaults[string] | undefined): Choice {
  if (!d) return "none";
  if (d.preset === "equal" || d.preset === "half") return "half";
  if (d.preset === "personal") return "personal";
  if (d.preset === "full_for_other") return "all_other";
  if (d.preset === "percentage") return "custom";
  return "kept";
}

/** The whole map with one category's choice replaced (the endpoint takes the full object). */
export function defaultsBody(current: CategoryDefaults, category: number, choice: Choice, percent: number): Record<string, unknown> {
  const next: Record<string, unknown> = { ...current };
  delete next[String(category)];
  if (choice === "half") next[category] = { preset: "equal", params: {} };
  if (choice === "personal") next[category] = { preset: "personal", params: {} };
  if (choice === "all_other") next[category] = { preset: "full_for_other", params: {} };
  if (choice === "custom") next[category] = { preset: "percentage", params: { percent_payer: percent } };
  return next;
}
