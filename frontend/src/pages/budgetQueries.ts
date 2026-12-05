import { useQuery } from "@tanstack/react-query";

import { api, type GroupDetail, type GroupSummary, type Schemas } from "../api";
import { useMe } from "../auth";

export type BudgetStatus = Schemas["BudgetStatus"];
export type BudgetOut = Schemas["BudgetOut"];

export const budgetsKey = (homeId: number) => ["budgets", homeId] as const;

/** The caller's Home id: budgets live on the main group only (null for guests / no Home). */
export function useHomeId(): number | null {
  const { data: me } = useMe();
  return me?.authenticated ? (me.profile?.main_group_id ?? null) : null;
}

export function useBudgetStatus(month: string, enabled = true) {
  const homeId = useHomeId();
  return useQuery({
    queryKey: [...budgetsKey(homeId ?? 0), "status", month],
    queryFn: () => api<BudgetStatus>("GET", `/groups/${homeId}/budgets/status/?month=${month}`),
    enabled: enabled && homeId != null,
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
