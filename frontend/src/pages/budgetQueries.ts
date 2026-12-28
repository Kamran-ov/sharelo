import { useQuery } from "@tanstack/react-query";

import { api, type GroupDetail, type GroupSummary, type Schemas } from "../api";
import { useMe } from "../auth";
import { monthParam } from "../lib/budgets";
import { periodRange, type AnyPeriod } from "../lib/insights";

export type BudgetStatus = Schemas["BudgetStatus"];
export type BudgetOut = Schemas["BudgetOut"];

export const budgetsKey = (homeId: number) => ["budgets", homeId] as const;

/** The caller's Home id: budgets live on the main group only (null for guests / no Home). */
export function useHomeId(): number | null {
  const { data: me } = useMe();
  return me?.authenticated ? (me.profile?.main_group_id ?? null) : null;
}

/** A month's budgets with its year's (`{month}`), or only a year's (`{year}`). */
export type BudgetPeriodQuery = { month: string } | { year: number };

/** The query of an Insights period; null for a free range, which has no budgets. */
export function budgetPeriod(p: AnyPeriod): BudgetPeriodQuery | null {
  if (p.kind === "month") return { month: monthParam(periodRange(p).from) };
  return p.kind === "year" ? { year: p.year } : null;
}

export function useBudgetStatus(period: BudgetPeriodQuery | null, enabled = true) {
  const homeId = useHomeId();
  const query = period === null ? "" : "month" in period ? `month=${period.month}` : `year=${period.year}`;
  return useQuery({
    queryKey: [...budgetsKey(homeId ?? 0), "status", query],
    queryFn: () => api<BudgetStatus>("GET", `/groups/${homeId}/budgets/status/?${query}`),
    enabled: enabled && homeId != null && period !== null,
  });
}

/** Whether the caller's Home is a solo group (036). Insights always show Home figures, so the Home
 *  — not the open group — decides between "my spending" and "our shares". Reads the open group
 *  when it is the Home, else the (usually cached) groups list. */
export function useHomeIsSolo(group: Pick<GroupDetail, "id" | "is_solo">): boolean {
  const homeId = useHomeId();
  const here = homeId === group.id;
  const list = useQuery({
    queryKey: ["groups"],
    queryFn: () => api<GroupSummary[]>("GET", "/groups/"),
    enabled: homeId != null && !here,
  });
  if (homeId == null) return false;
  if (here) return group.is_solo;
  const rows = Array.isArray(list.data) ? list.data : [];
  return rows.find((g) => g.id === homeId)?.is_solo ?? false;
}
