// The KPI strip (054): every figure is an API figure, formatted only. A tile that does not apply
// to the chosen period says why instead of showing a number it cannot have.
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { BudgetStatusRow } from "../../lib/budgets";
import { formatMoney } from "../../lib/money";

export type Tile = {
  key: string;
  label: string;
  value: string;
  sub?: ReactNode;
  to?: string;
  onClick?: () => void;
  /** Shown instead of a value when the tile does not apply. */
  reason?: string;
};

export function KpiStrip({ tiles }: { tiles: Tile[] }) {
  return (
    <section aria-label="Key figures" data-testid="kpi-strip" className="grid grid-cols-[repeat(auto-fit,minmax(11rem,1fr))] gap-3">
      {tiles.map((t) => {
        const value = t.reason ? (
          <span className="font-heading text-2xl font-semibold text-muted">—</span>
        ) : (
          <span className="font-heading text-2xl font-semibold tabular-nums" data-testid={`kpi-${t.key}`}>
            {t.value}
          </span>
        );
        const link = t.to ? (
          <Link to={t.to} className="text-ink underline-offset-4 hover:underline">
            {value}
          </Link>
        ) : t.onClick ? (
          <button type="button" className="text-left text-ink underline-offset-4 hover:underline" onClick={t.onClick}>
            {value}
          </button>
        ) : (
          value
        );
        return (
          <div key={t.key} className="flex min-w-0 flex-col gap-1 rounded-card border border-line bg-card px-4 py-3" data-testid="kpi-tile" data-kpi={t.key}>
            <span className="text-xs font-medium text-muted">{t.label}</span>
            {link}
            {t.reason ? <span className="text-xs text-muted">{t.reason}</span> : t.sub && <span className="text-xs text-muted">{t.sub}</span>}
          </div>
        );
      })}
    </section>
  );
}

/** "5 budgets · 1 over · 1 almost used": counts by state, never a summed amount (a level-1 budget
 *  overlaps its children's budgets, so limits and spending cannot be added up). */
export function budgetCounts(rows: BudgetStatusRow[]): { value: string; sub: string } {
  const over = rows.filter((r) => r.state === "over").length;
  const warning = rows.filter((r) => r.state === "warning").length;
  const parts = [over > 0 ? `${over} over` : "", warning > 0 ? `${warning} almost used` : ""].filter(Boolean);
  return { value: `${rows.length} ${rows.length === 1 ? "budget" : "budgets"}`, sub: parts.length > 0 ? parts.join(" · ") : "all on track" };
}

export const moneyValue = (cents: number) => formatMoney(cents);
