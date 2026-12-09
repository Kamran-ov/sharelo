import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "../api";
import { groupKey } from "./GroupShell";

/** Add a placeholder member (017): the phone Settings form and the desktop members table (055). */
export function useAddPerson(groupId: number, onAdded: () => void) {
  const qc = useQueryClient();
  const add = useMutation({
    mutationFn: (name: string) => api("POST", `/groups/${groupId}/members/`, { display_name: name }),
    onSuccess: async () => {
      onAdded();
      // A second member ends solo mode (036): the tabs, hero and groups-list tag all change.
      await Promise.all([
        qc.invalidateQueries({ queryKey: groupKey(String(groupId)) }),
        qc.invalidateQueries({ queryKey: ["groups"] }),
        qc.invalidateQueries({ queryKey: ["spent", groupId] }),
        qc.invalidateQueries({ queryKey: ["balances", groupId] }),
      ]);
    },
  });
  const error = add.error instanceof ApiError ? add.error.detail || add.error.code : null;
  return { add, error };
}
