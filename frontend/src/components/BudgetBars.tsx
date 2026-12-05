// Ticket 029: budget progress rows. State is shown by an icon and words as well as colour;
// every colour is a theme name from tokens.css (warning = --money-owe, over = --danger).
import { budgetLine, type BudgetState, type BudgetStatusRow } from "../lib/budgets";
import Icon from "./Icon";

const FILL: Record<BudgetState, string> = { ok: "bg-primary", warning: "bg-owe", over: "bg-danger" };
const TEXT: Record<BudgetState, string> = { ok: "text-muted", warning: "text-owe", over: "text-danger" };

export function BudgetBar({ row, showName = true }: { row: BudgetStatusRow; showName?: boolean }) {
  const line = budgetLine(row);
  return (
    <li className="space-y-1.5" data-testid="budget-row" data-state={row.state}>
      <div className="flex items-baseline justify-between gap-2 text-md">
        {showName && <span className="min-w-0 break-words font-medium">{row.category_label}</span>}
        <b className="shrink-0 tabular-nums">{line.spentText}</b>
      </div>
      <div className="h-2.5 overflow-hidden rounded-pill bg-sunken" role="img" aria-label={line.ariaLabel}>
        <div className={`h-full rounded-pill ${FILL[row.state]}`} style={{ width: `${line.barWidth}%` }} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-2 text-xs">
        <span className={`flex items-center gap-1 ${TEXT[row.state]}`} data-testid="budget-state">
          {row.state !== "ok" && <Icon name={row.state === "over" ? "over" : "warning"} size={14} strokeWidth={2.5} />}
          <span className={row.state === "ok" ? "" : "font-semibold"}>
            {line.percentText}
            {line.stateWords && ` · ${line.stateWords}`}
          </span>
        </span>
        {line.projectedText && <span className="text-muted">{line.projectedText}</span>}
      </div>
    </li>
  );
}

export default function BudgetBars({ rows, title = "Budgets", showName = true }: { rows: BudgetStatusRow[]; title?: string; showName?: boolean }) {
  return (
    <section aria-label={title} className="space-y-3 rounded-card border border-line bg-card p-4">
      <h2 className="font-heading text-md font-semibold">{title}</h2>
      <ul className="space-y-3.5">
        {rows.map((r) => (
          <BudgetBar key={r.budget_id} row={r} showName={showName} />
        ))}
      </ul>
    </section>
  );
}
