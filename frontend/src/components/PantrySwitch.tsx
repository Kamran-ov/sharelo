import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, type GroupDetail } from "../api";
import { useMe } from "../auth";
import { groupKey } from "../pages/GroupShell";
import { errorText } from "../pages/useExpenseActions";
import { useNeedsInternet } from "./Offline";
import { ErrorText } from "./ui";

/** Ticket 093: one switch for everybody in the group. */
export const PANTRY_TEXT = "A shopping list and what you have at home, for everybody in this group.";

export function PantryCheckbox({ on, disabled, onChange }: { on: boolean; disabled?: boolean; onChange: (on: boolean) => void }) {
  return (
    <div>
      <label className="flex min-h-11 items-center gap-3">
        <input type="checkbox" className="size-5" checked={on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
        <span>Pantry &amp; meals</span>
      </label>
      <p className="text-sm text-muted">{PANTRY_TEXT}</p>
    </div>
  );
}

export function PantryCard({ group }: { group: GroupDetail }) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const offline = useNeedsInternet();
  const save = useMutation({
    mutationFn: (pantry_on: boolean) => api<GroupDetail>("PATCH", `/groups/${group.id}/`, { pantry_on }),
    onSuccess: (next) => {
      qc.setQueryData(groupKey(String(group.id)), next);
      void qc.invalidateQueries({ queryKey: ["groups"] });
    },
  });
  return (
    <div className="space-y-2 rounded-card border border-line bg-card p-4" data-testid="pantry-card">
      <PantryCheckbox on={group.pantry_on} disabled={!me?.profile || save.isPending || offline !== null} onChange={(on) => save.mutate(on)} />
      <p className="text-sm text-muted">{me?.profile ? "Switching it off hides both for everybody and deletes nothing." : "Sign in with an account to change this."}</p>
      {save.isError && <ErrorText>{errorText(save.error)}</ErrorText>}
    </div>
  );
}
