// Ticket 056: the state of the groups list screens. Filters live in the URL (the only state),
// sort and open sections per device, and the two writes (type, hide) invalidate the list.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type GroupDetail, type GroupKind, type GroupListRow } from "../api";
import { groupFiltersQuery, parseGroupFilters, readSort, readStored, SORT_KEY, writeStored, type GroupFilters, type Sort } from "../lib/groupList";
import { groupKey } from "./GroupShell";

export const groupsKey = ["groups"] as const;

export function useGroupRows() {
  return useQuery({ queryKey: groupsKey, queryFn: () => api<GroupListRow[]>("GET", "/groups/") });
}

export function useGroupFilters(): [GroupFilters, (next: GroupFilters) => void] {
  const [params, setParams] = useSearchParams();
  const filters = parseGroupFilters(params);
  return [filters, (next) => setParams(groupFiltersQuery(next), { replace: true })];
}

export function useSort(): [Sort, (s: Sort) => void] {
  const [sort, setSort] = useState<Sort>(readSort);
  return [
    sort,
    (s) => {
      setSort(s);
      writeStored(SORT_KEY, s);
    },
  ];
}

/** A section's expanded state, remembered per device; collapsed until opened. */
export function useStoredOpen(key: string): [boolean, () => void] {
  const [open, setOpen] = useState(() => readStored(key) === "1");
  return [
    open,
    () => {
      setOpen(!open);
      writeStored(key, open ? "0" : "1");
    },
  ];
}

export function useHideGroup() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, hidden }: { id: number; hidden: boolean }) => api<{ hidden: boolean }>("POST", `/groups/${id}/hide`, { hidden }),
    onSuccess: () => qc.invalidateQueries({ queryKey: groupsKey }),
  });
}

export function useGroupKind(groupId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (kind: GroupKind) => api<GroupDetail>("PATCH", `/groups/${groupId}/`, { kind }),
    onSuccess: () =>
      Promise.all([qc.invalidateQueries({ queryKey: groupsKey }), qc.invalidateQueries({ queryKey: groupKey(String(groupId)) })]),
  });
}
