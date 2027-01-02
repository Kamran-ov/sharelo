import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, type CategoryDefaults, type CategoryNode, type ExpenseRow, type GroupDetail, type GroupSummary } from "../api";
import { LoadFailure, LoadingBlock } from "../components/ui";
import { useReceiptRefresh, type FormFile } from "../components/Receipts";
import { sendReceipts } from "../lib/receiptUploads";
import type { FormValues } from "../lib/expenseBody";
import { groupKey } from "../pages/GroupShell";
import { useExpenseActions } from "../pages/useExpenseActions";
import ExpensePanel from "./ExpensePanel";
import SidePanel from "./ui/SidePanel";
import { useCategories } from "../lib/categories";

/** 073: it waits on this device; there is nothing to undo on the server yet. */
export type OnWaits = (description: string, another: boolean) => void;
export type OnSaved = (row: ExpenseRow, group: GroupDetail, another: boolean) => void;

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
  copyOf,
  category,
  notice,
  onClose,
  onSaved,
  onWaits,
}: {
  group: GroupDetail;
  choice?: React.ReactNode;
  copyOf?: ExpenseRow;
  category?: number;
  notice?: React.ReactNode;
  onClose: () => void;
  onSaved: OnSaved;
  onWaits: OnWaits;
}) {
  const tree = useCategories(group.id);
  const defaults = useQuery({ queryKey: ["defaults", group.id], queryFn: () => api<CategoryDefaults>("GET", `/groups/${group.id}/category-defaults/`) });
  const actions = useExpenseActions(group, defaults.data);
  const refreshReceipts = useReceiptRefresh();
  // 087: once the panel is closed, a refusal has no form to go to; the expense then stays in the list with its reason.
  const shown = useRef(false);
  useEffect(() => {
    shown.current = true;
    return () => void (shown.current = false);
  }, []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reopen, setReopen] = useState<{ draft: Partial<FormValues>; files: FormFile[]; n: number } | null>(null);

  const failed = [tree, defaults].find((q) => q.isError);
  if (failed) {
    return (
      <SidePanel title="Add expense" onClose={onClose}>
        {choice}
        <LoadFailure label="the expense form" error={failed.error} retrying={failed.isFetching} onRetry={() => [tree, defaults].forEach((q) => q.isError && void q.refetch())} />
      </SidePanel>
    );
  }
  if (!tree.data || !defaults.data) {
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
      tree={tree.data}
      defaults={defaults.data}
      draft={reopen?.draft ?? (category === undefined ? undefined : { category })}
      draftFiles={reopen?.files}
      copyOf={copyOf}
      notice={notice}
      error={error}
      busy={busy}
      before={choice}
      onClose={onClose}
      onSubmit={async (s) => {
        setBusy(true);
        try {
          const row = await actions.create(s, { open: () => shown.current });
          setError(null);
          if (!row) {
            if (shown.current) onWaits(s.values.description.trim(), s.another);
            return true;
          }
          // First the notice (its 10 seconds start now, 069 §7), then the lists.
          onSaved(row, group, s.another);
          sendReceipts({ groupId: group.id, expenseId: row.id, description: row.description, refresh: refreshReceipts }, s.files);
          void actions.refresh();
          return true;
        } catch (e) {
          const next = await actions.reopenAfter(s.values, e);
          setError(next.error);
          // Only a group that changed under the form (036) needs a new one; else it stays as typed.
          if (next.draft !== s.values) setReopen((r) => ({ draft: next.draft, files: s.files, n: (r?.n ?? 0) + 1 }));
          return false;
        } finally {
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
  copyOf,
  category,
  notice,
  onClose,
  onSaved,
  onWaits = () => undefined,
}: {
  groupId: number | null;
  /** 069 "Add again". */
  copyOf?: ExpenseRow;
  /** Chosen already, after a shopping trip (093). */
  category?: number;
  /** The "Saved" notice while the panel is open. */
  notice?: React.ReactNode;
  onClose: () => void;
  onSaved: OnSaved;
  onWaits?: OnWaits;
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
  return <Loaded group={group.data} choice={choice} copyOf={copyOf} category={category} notice={notice} onClose={onClose} onSaved={onSaved} onWaits={onWaits} />;
}
