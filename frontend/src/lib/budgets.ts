// Ticket 029: budget rows as text. Every money figure is an API field (spent, limit, over_by,
// projected); the only arithmetic here is a display ratio for the bar width.
import type { Schemas } from "../api";
import { formatMoney } from "./insights";

export type BudgetStatusRow = Schemas["BudgetStatusRow"];
export type BudgetState = BudgetStatusRow["state"];

export type BudgetLine = {
  spentText: string;
  percentText: string;
  stateWords: string | null;
  projectedText: string | null;
  barWidth: number;
  ariaLabel: string;
};

/** 782 → "78.2%", 800 → "80%": tenths of a percent from the API, floored there. */
export function percentText(tenths: number): string {
  const whole = Math.floor(tenths / 10);
  const rest = tenths % 10;
  return rest === 0 ? `${whole}%` : `${whole}.${rest}%`;
}

export function stateWords(row: Pick<BudgetStatusRow, "state" | "over_by_cents">): string | null {
  if (row.state === "over") return `over by ${formatMoney(row.over_by_cents)}`;
  if (row.state === "warning") return "almost used";
  return null;
}

export function budgetLine(row: BudgetStatusRow): BudgetLine {
  const spentText = `${formatMoney(row.spent_cents)} / ${formatMoney(row.limit_cents)}`;
  const pct = percentText(row.percent_tenths);
  const words = stateWords(row);
  const projectedText = row.projected_over && row.projected_cents != null ? `on track to ${formatMoney(row.projected_cents)}` : null;
  const parts = [`${row.category_label}: ${formatMoney(row.spent_cents)} of ${formatMoney(row.limit_cents)}`, pct, words, projectedText].filter(Boolean);
  return {
    spentText,
    percentText: pct,
    stateWords: words,
    projectedText,
    barWidth: Math.min(100, row.percent_tenths / 10),
    ariaLabel: parts.join(", "),
  };
}

/** "2026-11-01" → "2026-11", the status endpoint's month. */
export const monthParam = (from: string) => from.slice(0, 7);
