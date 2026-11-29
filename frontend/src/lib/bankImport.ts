/**
 * Review list helpers. No split rule lives here: the suggestion and the per-category Shared split
 * both come from the server; this file only picks between them and formats.
 */

export type Params = Record<string, unknown>;
export type Decision = "shared" | "personal" | "skip";

/** The row buttons: a solo group (036) has Add (sent as `personal`) and Skip, no Shared. */
export function decisionButtons(solo: boolean): { decision: Decision; label: string }[] {
  if (solo)
    return [
      { decision: "personal", label: "Add" },
      { decision: "skip", label: "Skip" },
    ];
  return [
    { decision: "shared", label: "Shared" },
    { decision: "personal", label: "Personal" },
    { decision: "skip", label: "Skip" },
  ];
}

export interface Triple {
  category: number;
  preset: string;
  params: Params;
}

interface SuggestionLike {
  category: number;
  preset: string;
  params: Params;
}

/**
 * What a row shows and sends. The suggested category keeps the suggestion's own split (a rule's or
 * the last choice's); any other category takes `categorySplits[category]` from the same response.
 * Mirrors `resolve_row` step 3 on the server. `null` when the server sent no split for it.
 */
export function rowChoice(
  suggestion: SuggestionLike,
  categorySplits: Record<string, { preset: string; params: Params }>,
  chosen?: number,
  solo = false,
): Triple | null {
  // A solo group (036) only adds personal expenses, so any category works and no split is shown.
  if (solo) return { category: chosen ?? suggestion.category, preset: "personal", params: {} };
  if (chosen === undefined || chosen === suggestion.category) {
    return { category: suggestion.category, preset: suggestion.preset, params: suggestion.params };
  }
  const split = categorySplits[String(chosen)];
  return split ? { category: chosen, preset: split.preset, params: split.params } : null;
}

/** Human label for a Shared split, seen from `me` (the payer). */
export function splitLabel(preset: string, params: Params, me: number, memberIds: number[]): string {
  const two = memberIds.length === 2;
  switch (preset) {
    case "equal":
      return two ? "50/50" : `Equal (${memberIds.length})`;
    case "personal":
      return "Only me";
    case "full_for_other":
      return "All the other";
    case "percentage": {
      const bp = (params.basis_points ?? {}) as Record<string, number>;
      const mine = bp[String(me)];
      if (two && typeof mine === "number" && mine % 100 === 0) return `${mine / 100}/${100 - mine / 100}`;
      return "Custom %";
    }
    default:
      return "Custom";
  }
}

export function resolveBody(decision: Decision, triple: Triple, remember: boolean, description?: string): Record<string, unknown> {
  if (decision === "skip") return { decision };
  const text = description === undefined ? {} : { description };
  if (decision === "personal") return { decision, category: triple.category, remember, ...text };
  return { decision, category: triple.category, preset: triple.preset, params: triple.params, remember, ...text };
}

/** One line once a row is decided; the description leads when there is one. */
export function resultLine(decision: Decision, categoryName: string, label: string, description?: string, solo = false): string {
  if (decision === "skip") return "Skipped";
  if (solo) return [description ? `Added · ${description}` : "Added", categoryName].join(" · ");
  const head = description ? `${decision === "personal" ? "Personal" : "Shared"} · ${description}` : decision === "personal" ? "Personal" : "Shared";
  if (decision === "personal") return `${head} · ${categoryName}`;
  return `${head} · ${categoryName} · ${label}`;
}

/** Where a suggestion came from, as the small hint under a row; null when there is nothing to say. */
export function historyHint(suggestion: { basis: string; times_used: number }): string | null {
  if (suggestion.basis === "history") return `from history · used ${suggestion.times_used}×`;
  if (suggestion.basis === "rule") return "from shop rule";
  return null;
}
