import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, type CategoryDefaults, type CategoryNode, type ExpensePage, type ExpenseRow, type GroupDetail, type GroupSummary } from "../api";
import { LoadFailure, LoadingBlock } from "../components/ui";
import type { FormValues } from "../lib/expenseBody";
import { groupKey } from "../pages/GroupShell";
import { useExpenseActions } from "../pages/useExpenseActions";
import ExpensePanel from "./ExpensePanel";
import SidePanel from "./ui/SidePanel";

/** Main group first, then by name: the order of the sidebar and of every group choice (052). */
export function orderGroups<T extends { name: string; is_main: boolean }>(groups: T[]): T[] {
  return [...groups].sort((a, b) => Number(b.is_main) - Number(a.is_main) || a.name.localeCompare(b.name));
}

function GroupChoice({ groups, value, onChange }: { groups: GroupSummary[]; value: number; onChange: (id: number) => void }) {
  return (
    <label className="flex flex-col gap-1 text-sm text-muted">
      Group
      <select className="h-10 w-full min-w-0 rounded-sm border border-line bg-card px-3 text-md text-ink" value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {groups.map((g) => (
          <option key={g.id} value={g.id}>
            {g.name}
          </option>
        ))}
      </select>
    </label>
  );
}

function Loaded({
  group,
  choice,
  onClose,
  onSaved,
}: {
  group: GroupDetail;
  choice?: React.ReactNode;
  onClose: () => void;
  onSaved: (row: ExpenseRow, group: GroupDetail) => void;
}) {
  const tree = useQuery({ queryKey: ["categories"], queryFn: () => api<CategoryNode[]>("GET", "/categories/") });
  const defaults = useQuery({ queryKey: ["defaults", group.id], queryFn: () => api<CategoryDefaults>("GET", `/groups/${group.id}/category-defaults/`) });
  const recent = useQuery({ queryKey: ["expenses", group.id, "recent"], queryFn: () => api<ExpensePage>("GET", `/groups/${group.id}/expenses/?page=1`) });
  const actions = useExpenseActions(group, defaults.data);
  const [busy, setBusy] = useState(false);
  const [reopen, setReopen] = useState<{ draft: FormValues; error: string; n: number } | null>(null);

  const failed = [tree, defaults, recent].find((q) => q.isError);
  if (failed) {
    return (
      <SidePanel title="Add expense" onClose={onClose}>
        {choice}
        <LoadFailure label="the expense form" error={failed.error} retrying={failed.isFetching} onRetry={() => [tree, defaults, recent].forEach((q) => q.isError && void q.refetch())} />
      </SidePanel>
    );
  }
  if (!tree.data || !defaults.data || !recent.data) {
    return (
      <SidePanel title="Add expense" onClose={onClose}>
        {choice}
        <LoadingBlock label="the expense form" />
      </SidePanel>
    );
  }
  return (
    <ExpensePanel
      key={`${group.id}-${reopen?.n ?? 0}`}
      group={group}
      recent={recent.data.results}
      tree={tree.data}
      defaults={defaults.data}
      draft={reopen?.draft}
      error={reopen?.error}
      busy={busy}
      before={choice}
      onClose={onClose}
      onSubmit={async (s) => {
        setBusy(true);
        try {
          const row = await actions.create(s.body);
          await actions.refresh();
          onSaved(row, group);
        } catch (e) {
          const next = await actions.reopenAfter(s.values, e);
          setReopen((r) => ({ ...next, n: (r?.n ?? 0) + 1 }));
          setBusy(false);
        }
      }}
    />
  );
}

/**
 * The shell's "Add expense" (button and `N`). In a group it adds there; outside one it asks which
 * group, main group first. No pending row: the panel closes once the server has the expense.
 */
export default function AddExpensePanel({
  groupId,
  onClose,
  onSaved,
}: {
  groupId: number | null;
  onClose: () => void;
  onSaved: (row: ExpenseRow, group: GroupDetail) => void;
}) {
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => api<GroupSummary[]>("GET", "/groups/"), enabled: groupId === null });
  const ordered = orderGroups(groups.data ?? []);
  const [picked, setPicked] = useState<number | null>(null);
  const chosen = groupId ?? picked ?? ordered[0]?.id ?? null;
  const group = useQuery({
    queryKey: groupKey(String(chosen)),
    queryFn: () => api<GroupDetail>("GET", `/groups/${chosen}/`),
    enabled: chosen !== null,
    retry: false,
  });
  const choice = groupId === null && ordered.length > 0 && chosen !== null ? <GroupChoice groups={ordered} value={chosen} onChange={setPicked} /> : undefined;

  if (groupId === null && groups.isError) {
    return (
      <SidePanel title="Add expense" onClose={onClose}>
        <LoadFailure label="your groups" error={groups.error} retrying={groups.isFetching} onRetry={() => void groups.refetch()} />
      </SidePanel>
    );
  }
  if (groupId === null && groups.isSuccess && ordered.length === 0) {
    return (
      <SidePanel title="Add expense" onClose={onClose}>
        <p className="text-muted">Create a group first.</p>
      </SidePanel>
    );
  }
  if (group.isError) {
    return (
      <SidePanel title="Add expense" onClose={onClose}>
        {choice}
        <LoadFailure label="this group" error={group.error} retrying={group.isFetching} onRetry={() => void group.refetch()} />
      </SidePanel>
    );
  }
  if (!group.data) {
    return (
      <SidePanel title="Add expense" onClose={onClose}>
        <LoadingBlock label="the expense form" />
      </SidePanel>
    );
  }
  return <Loaded group={group.data} choice={choice} onClose={onClose} onSaved={onSaved} />;
}
