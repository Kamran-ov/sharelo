import { useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "../api";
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
