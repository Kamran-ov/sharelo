import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";

import { api, type GroupDetail } from "../api";
import { useMe } from "../auth";
import { useOnline } from "../lib/connection";
import { newId } from "../lib/newId";
import { amountText, applyChanges, nameKey, toLines, uids, type Amount, type Change, type Line, type Section, type ShoppingItem, type ShoppingListData, type Suggestion } from "../lib/shopping";
import { dropChanges, keepsChanges, listPath, mineOf, onList, record, retryChange, useShoppingQueue, type WaitingChange } from "../lib/shoppingQueue";
import { errorText } from "./useExpenseActions";

export const shoppingKey = (groupId: number) => ["shopping", groupId] as const;
export const suggestionsKey = (groupId: number) => ["shopping-suggestions", groupId] as const;

/** How often the list is asked for while somebody looks at it, so that two phones see each other. */
export const LOOK_EVERY_MS = 5_000;

/** An answer that left before a newer one came must not untick anything for a moment. */
const newest = (a: ShoppingListData | undefined, b: ShoppingListData): ShoppingListData => (a && a.revision > b.revision ? a : b);

export async function readList(qc: QueryClient, groupId: number): Promise<ShoppingListData> {
  const answer = await api<ShoppingListData>("GET", listPath(groupId));
  return newest(qc.getQueryData<ShoppingListData>(shoppingKey(groupId)), answer);
}

export interface Typed extends Amount {
  name: string;
  note: string;
}
export interface Notice {
  n: number;
  message: string;
  undo?: () => void;
}

/** The list as this person sees it: the server's, with the changes that wait here. The same for both layouts. */
export function useShopping(group: GroupDetail) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const online = useOnline();
  const list = useQuery({
    queryKey: shoppingKey(group.id),
    queryFn: () => readList(qc, group.id),
    refetchInterval: online ? LOOK_EVERY_MS : false,
    refetchOnWindowFocus: "always",
    retry: false,
  });
  const suggested = useQuery({
    queryKey: suggestionsKey(group.id),
    queryFn: () => api<Suggestion[]>("GET", `${listPath(group.id)}suggestions/`),
    retry: false,
  });
  useEffect(
    () =>
      onList((groupId, answer) => {
        qc.setQueryData<ShoppingListData>(shoppingKey(groupId), (now) => newest(now, answer));
      }),
    [qc],
  );

  const queue = useShoppingQueue();
  const mine = useMemo(() => mineOf(queue.rows, me).filter((r) => r.groupId === group.id), [queue.rows, me, group.id]);
  const waiting = useMemo(() => mine.filter((r) => r.state === "waiting"), [mine]);
  const known = useMemo(() => new Map((suggested.data ?? []).map((s) => [nameKey(s.name), s.section])), [suggested.data]);
  const items = useMemo(() => (list.data ? applyChanges(list.data.items, waiting, (key) => known.get(key) ?? "other") : undefined), [list.data, waiting, known]);
  const lines = useMemo(() => toLines(items ?? []), [items]);

  const [notice, setNotice] = useState<Notice | null>(null);
  const [error, setError] = useState<string | null>(null);
  const clearNotice = useCallback(() => setNotice(null), []);

  /** True once the changes are safe on this device. */
  const change = async (changes: { change: Change; seen?: ShoppingItem[] }[], then?: Omit<Notice, "n">): Promise<boolean> => {
    try {
      await record(group, me, changes);
      setError(null);
      if (then) setNotice({ n: Date.now(), ...then });
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    }
  };
  const undo = (c: Change, seen?: ShoppingItem[]) => () => {
    setNotice(null);
    void change([{ change: c, seen }]);
  };

  const add = (t: Typed): Promise<boolean> => {
    const item = newId();
    const before = lines.find((l) => !l.ticked && l.unit === t.unit && nameKey(l.name) === nameKey(t.name));
    const after = toLines(applyChanges(before?.items ?? [], [{ change: { type: "add", item, ...t } }]))[0];
    const message = before ? (before.amount_milli === after.amount_milli ? `${before.name} is on the list already` : `${before.name} is now ${amountText(after)}`) : `Added ${after.name}`;
    return change([{ change: { type: "add", item, ...t } }], { message, undo: undo({ type: "remove", items: [item] }) });
  };
  const tick = (l: Line) => change([{ change: { type: "tick", items: uids(l) } }], { message: `${l.name} is in the basket`, undo: undo({ type: "untick", items: uids(l) }) });
  const untick = (l: Line) => change([{ change: { type: "untick", items: uids(l) } }], { message: `${l.name} is back on the list` });
  const remove = (l: Line) => change([{ change: { type: "remove", items: uids(l) } }], { message: `Removed ${l.name}`, undo: undo({ type: "restore", items: uids(l) }, l.items) });
  const save = (l: Line, t: Typed, section: Section) => {
    const changes: { change: Change }[] = [];
    if (t.name !== l.name || t.note !== l.note || t.unit !== l.unit || t.amount_milli !== l.amount_milli) changes.push({ change: { type: "edit", items: uids(l), ...t } });
    if (section !== l.section) changes.push({ change: { type: "section", name: t.name, section } });
    return changes.length > 0 ? change(changes) : Promise.resolve(true);
  };
  const finish = async (done: Line[]) => {
    const ok = await change([{ change: { type: "finish", items: done.flatMap(uids) } }], { message: "Shopping finished" });
    if (ok) void qc.invalidateQueries({ queryKey: suggestionsKey(group.id) });
    return ok;
  };
  /** "Add it" on an edit whose line was bought or removed meanwhile. */
  const addInstead = async (r: WaitingChange) => {
    if (r.change.type !== "edit") return;
    const { name, amount_milli = null, unit = "", note = "" } = r.change;
    if (await add({ name, amount_milli, unit, note })) await dropChanges([r.id]);
  };

  return {
    list,
    /** null while nothing is known yet. */
    lines: items ? lines : null,
    suggestions: suggested.data ?? [],
    waiting: waiting.length,
    /** Typed and not taken by the server: shown until the person has decided. */
    open: mine.filter((r) => r.state === "refused" || r.state === "gone"),
    trouble: queue.trouble[group.id] ?? null,
    online,
    keeps: keepsChanges(),
    notice,
    clearNotice,
    error,
    add,
    tick,
    untick,
    remove,
    save,
    finish,
    addInstead,
    retry: (r: WaitingChange) => void retryChange(r),
    drop: (r: WaitingChange) => void dropChanges([r.id]),
  };
}
export type Shopping = ReturnType<typeof useShopping>;
