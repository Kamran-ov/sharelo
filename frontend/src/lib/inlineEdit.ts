/**
 * Ticket 057: the one rule for which desktop expense cells edit in place, which refuse, and
 * which open the side panel at a field instead. Pure; the bodies are always the form's own
 * (`buildPatchBody`), so a cell can only send what the edit form would.
 *
 * - Amount: 053's `inlineAmountBlock` (exact, several payers, foreign → refused in the cell).
 * - Paid by: a single payer and a split the form can read (`who`) — the form restates the split
 *   for the new payer from `who`; otherwise the panel opens at the payer field.
 * - Split: equal / personal / full_for_other the form can read; percentage, exact and shares need
 *   numbers, so the panel opens at the split field.
 * - A solo group (036) has no payer or split to change.
 */
import { inlineAmountBlock, type AmountShape } from "./inlineAmount";
import type { Who } from "./presets";

export { EXACT_REASON, FOREIGN_REASON, PAYERS_REASON, inlineAmountBlock } from "./inlineAmount";

export type InlineField = "amount" | "payer" | "split";
export type PanelField = "payer" | "split";
export type InlineVerdict = { kind: "ok" } | { kind: "refuse"; reason: string } | { kind: "panel"; focus: PanelField };

export interface RowShape extends AmountShape {
  /** The form's reading of the stored split (`detectPreset`), null when it cannot map it. */
  who: Who | null;
}

export const SOLO_REASON = "Just you in this group — nothing to split";
const NUMBERED = new Set(["percentage", "exact", "shares"]);

export function inlineBlock(field: InlineField, row: RowShape, group: { is_solo?: boolean }): InlineVerdict {
  if (field === "amount") {
    const reason = inlineAmountBlock(row);
    return reason ? { kind: "refuse", reason } : { kind: "ok" };
  }
  if (group.is_solo) return { kind: "refuse", reason: SOLO_REASON };
  if (field === "payer") {
    if (row.payerCount > 1 || row.who === null) return { kind: "panel", focus: "payer" };
    return { kind: "ok" };
  }
  if (NUMBERED.has(row.split_type) || row.who === null || row.who === "custom") return { kind: "panel", focus: "split" };
  return { kind: "ok" };
}

/** The Split cell's choices: the form's simple ones for this group size (`ExpensePanel`). */
export function splitChoices(memberCount: number, otherName: string): { who: Who; label: string }[] {
  return memberCount === 2
    ? [
        { who: "half", label: "50/50" },
        { who: "personal", label: "Only the payer" },
        { who: "all_other", label: `All ${otherName}` },
      ]
    : [
        { who: "equal", label: "Equal among everyone" },
        { who: "personal", label: "Only the payer" },
      ];
}

/** The value the Split select shows for a row ("" = not one of the simple choices). */
export function whoOfRow(who: Who | null): Who | "" {
  return who === null || who === "custom" ? "" : who;
}
