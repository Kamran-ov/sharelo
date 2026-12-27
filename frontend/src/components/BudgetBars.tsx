// Tickets 029 and 071: budget progress rows. State is shown by an icon and words as well as colour;
// every colour is a theme name from tokens.css (warning = --money-owe, over = --danger).
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { budgetLine, byPeriod, type BudgetState, type BudgetStatusRow, type BudgetView } from "../lib/budgets";
import { BUDGETS_HIDDEN_TEXT } from "../lib/people";
import Icon from "./Icon";

const FILL: Record<BudgetState, string> = { ok: "bg-primary", warning: "bg-owe", over: "bg-danger" };
const TEXT: Record<BudgetState, string> = { ok: "text-muted", warning: "text-owe", over: "text-danger" };

export function BudgetBar({ row, showName = true, action }: { row: BudgetStatusRow; showName?: boolean; action?: ReactNode }) {
  const line = budgetLine(row);
  return (
    <li className="space-y-1.5" data-testid="budget-row" data-state={row.state} data-period={row.period}>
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
      {line.carriedText && (
        <p className="text-xs tabular-nums text-muted" data-testid="budget-carried">
          {line.carriedText}
        </p>
      )}
      {line.paceText && (
        <p className="text-xs tabular-nums text-muted" data-testid="budget-pace">
          {line.paceText}
        </p>
      )}
      {action}
    </li>
  );
}

type RowAction = (row: BudgetStatusRow) => ReactNode;

function Rows({ rows, today, showName, action }: { rows: BudgetStatusRow[]; today: string; showName: boolean; action?: RowAction }) {
  const { monthly, yearly, yearTitle } = byPeriod(rows, today);
  const bars = (list: BudgetStatusRow[]) => (
    <ul className="space-y-3.5">
      {list.map((r) => (
        <BudgetBar key={r.budget_id} row={r} showName={showName} action={action?.(r)} />
      ))}
    </ul>
  );
  return (
    <>
      {monthly.length > 0 && bars(monthly)}
      {yearly.length > 0 && (
        <div className="space-y-2.5" data-testid="budgets-yearly">
          <h3 className="text-sm font-semibold text-muted">{yearTitle}</h3>
          {bars(yearly)}
        </div>
      )}
    </>
  );
}

const CARD = "space-y-3 rounded-card border border-line bg-card p-4";

/** The rows alone, for a page that has already chosen them (the category page). */
export default function BudgetBars({ rows, today, title = "Budgets", showName = true }: { rows: BudgetStatusRow[]; today: string; title?: string; showName?: boolean }) {
  return (
    <section aria-label={title} className={CARD}>
      <h2 className="font-heading text-md font-semibold">{title}</h2>
      <Rows rows={rows} today={today} showName={showName} />
    </section>
  );
}

/** The Insights card on both layouts: whoever is chosen, the same rows and the same words. */
export function BudgetsCard({ view, today, settings, onOwn, action }: { view: BudgetView; today: string; settings: string; onOwn: (id: number) => void; action?: RowAction }) {
  if (view.kind === "nothing") return null;
  if (view.kind === "paid") {
    return (
      <p className="rounded-card border border-line bg-card px-4 py-3 text-sm text-muted" data-testid="budgets-hidden">
        {BUDGETS_HIDDEN_TEXT}
      </p>
    );
  }
  if (view.kind === "none") {
    return (
      <p className="rounded-card border border-line bg-card px-4 py-3 text-sm text-muted" data-testid="budgets-none">
        {view.text}{" "}
        {view.mine && (
          <Link to={settings} className="font-semibold text-primary">
            Add one in Settings
          </Link>
        )}
      </p>
    );
  }
  const own = view.own;
  return (
    <section id="insights-budgets" aria-label={view.title} className={CARD}>
      <h2 className="font-heading text-md font-semibold">{view.title}</h2>
      <Rows rows={view.rows} today={today} showName action={action} />
      {own && (
        <button type="button" className="min-h-11 text-left text-sm font-semibold text-primary" data-testid="own-budgets" onClick={() => onOwn(own.id)}>
          {own.text}
        </button>
      )}
    </section>
  );
}
