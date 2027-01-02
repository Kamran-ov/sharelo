import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";

import { api, type GroupDetail, type Schemas } from "../api";
import { useMe } from "../auth";
import { useOnline } from "../lib/connection";
import { localToday } from "../lib/dates";
import { newId } from "../lib/newId";
import { applyAll, half, isFood, knowledge, markOf, packUids, toPackLines, type About, type AnyChange, type Arrival, type PackLine, type PantryData, type Place, type Recorded } from "../lib/pantry";
import type { ConfirmBody } from "../lib/receiptReading";
import { amountText, applyChanges, nameKey, toLines, uids, type Amount, type Change, type Line, type Section, type ShoppingItem, type ShoppingListData, type Suggestion } from "../lib/shopping";
import { dropChanges, keepsChanges, listPath, mineOf, onList, pantryPath, record, retryChange, useShoppingQueue, type WaitingChange } from "../lib/shoppingQueue";
import { useToday } from "../components/useToday";
import { errorText } from "./useExpenseActions";

export const shoppingKey = (groupId: number) => ["shopping", groupId] as const;
export const pantryKey = (groupId: number) => ["pantry", groupId] as const;
export const suggestionsKey = (groupId: number) => ["shopping-suggestions", groupId] as const;

/** How often the list is asked for while somebody looks at it, so that two phones see each other. */
export const LOOK_EVERY_MS = 5_000;

/** An answer that left before a newer one came must not untick anything for a moment. */
export const newest = <T extends { revision: number }>(a: T | undefined, b: T): T => (a && a.revision > b.revision ? a : b);

export async function readList(qc: QueryClient, groupId: number): Promise<ShoppingListData> {
  const answer = await api<ShoppingListData>("GET", listPath(groupId));
  return newest(qc.getQueryData<ShoppingListData>(shoppingKey(groupId)), answer);
}
export async function readPantry(qc: QueryClient, groupId: number): Promise<PantryData> {
  const answer = await api<PantryData>("GET", pantryPath(groupId));
  return newest(qc.getQueryData<PantryData>(pantryKey(groupId)), answer);
}

export interface Typed extends Amount {
  name: string;
  note: string;
}
export interface TypedPack extends Amount {
  name: string;
  /** Only when it was chosen by hand. */
  place?: Place;
  best_before: string | null;
}
export interface Notice {
  n: number;
  message: string;
  undo?: () => void;
  action?: { label: string; run: () => void };
}

/** Both lists as this person sees them: the server's, with the changes that wait here. `look`: the one on the screen. */
function useLists(group: GroupDetail, look: "list" | "pantry") {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const online = useOnline();
  const every = (which: typeof look) => ({
    refetchInterval: online && look === which ? LOOK_EVERY_MS : (false as const),
    refetchOnWindowFocus: "always" as const,
    retry: false,
  });
  const list = useQuery({ queryKey: shoppingKey(group.id), queryFn: () => readList(qc, group.id), ...every("list") });
  const pantry = useQuery({ queryKey: pantryKey(group.id), queryFn: () => readPantry(qc, group.id), ...every("pantry") });
  const suggested = useQuery({
    queryKey: suggestionsKey(group.id),
    queryFn: () => api<Suggestion[]>("GET", `${listPath(group.id)}suggestions/`),
    retry: false,
  });
  useEffect(
    () =>
      onList((groupId, answer, home) => {
        qc.setQueryData<ShoppingListData>(shoppingKey(groupId), (now) => newest(now, answer));
        if (home) qc.setQueryData<PantryData>(pantryKey(groupId), (now) => newest(now, home));
      }),
    [qc],
  );

  const queue = useShoppingQueue();
  const mine = useMemo(() => mineOf(queue.rows, me).filter((r) => r.groupId === group.id), [queue.rows, me, group.id]);
  const waiting = useMemo(() => mine.filter((r) => r.state === "waiting"), [mine]);
  const about = useMemo(() => knowledge(pantry.data?.items ?? [], suggested.data ?? [], list.data?.items ?? []), [pantry.data, suggested.data, list.data]);
  const both = useMemo(() => applyAll({ items: list.data?.items ?? [], pantry: pantry.data }, waiting, about), [list.data, pantry.data, waiting, about]);

  const [notice, setNotice] = useState<Notice | null>(null);
  const [error, setError] = useState<string | null>(null);
  const clearNotice = useCallback(() => setNotice(null), []);

  /** True once the changes are safe on this device. */
  const change = async (changes: Recorded[], then?: Omit<Notice, "n">): Promise<boolean> => {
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
  const undo = (...changes: Recorded[]) => () => {
    setNotice(null);
    void change(changes);
  };

  return {
    list,
    pantry,
    both,
    change,
    undo,
    shared: {
      suggestions: suggested.data ?? [],
      /** Where a product belongs, as far as this device knows. */
      aboutOf: (name: string): About => {
        const key = nameKey(name);
        const known = about(key);
        return { ...known, food: isFood(both.pantry, key, known) };
      },
      /** What the group marked: "not food" and "always have". */
      marked: (name: string) => markOf(both.pantry, nameKey(name)),
      mark: (name: string, marks: { food?: boolean; always_have?: boolean }) => change([{ change: { type: "product", name, ...marks } }]),
      waiting: waiting.length,
      /** Typed and not taken by the server: shown until the person has decided. */
      open: mine.filter((r) => r.state === "refused" || r.state === "gone"),
      trouble: queue.trouble[group.id] ?? null,
      online,
      keeps: keepsChanges(),
      notice,
      clearNotice,
      error,
      /** "Add it" on an edit whose line, or pack, was gone meanwhile. */
      addInstead: async (r: WaitingChange) => {
        const c = r.change;
        if (c.type !== "edit" && c.type !== "pantry_edit") return;
        const { name, amount_milli = null, unit = "" } = c;
        const again: AnyChange =
          c.type === "edit"
            ? { type: "add", item: newId(), name, amount_milli, unit, note: c.note ?? "" }
            : { type: "put", item: newId(), on: localToday(), name, amount_milli, unit, place: c.place, best_before: c.best_before ?? null };
        if (await change([{ change: again }], { message: `Added ${name}` })) await dropChanges([r.id]);
      },
      /** "It is food" on a refused one. Made again behind the mark: it was made before it, and the order is kept. */
      foodAfterAll: async (r: WaitingChange) => {
        const c = r.change;
        if (c.type !== "put" && c.type !== "pantry_edit") return;
        const again = c.type === "put" ? { ...c, item: newId() } : c;
        if (await change([{ change: { type: "product", name: c.name, food: true } }, { change: again }])) await dropChanges([r.id]);
      },
      retry: (r: WaitingChange) => void retryChange(r),
      drop: (r: WaitingChange) => void dropChanges([r.id]),
    },
  };
}
export type Shared = ReturnType<typeof useLists>["shared"];

/** The shopping list. The same for both layouts. */
export function useShopping(group: GroupDetail) {
  const qc = useQueryClient();
  const { list, both, change, undo, shared } = useLists(group, "list");
  const lines = useMemo(() => toLines(both.items), [both]);

  const add = (t: Typed): Promise<boolean> => {
    const item = newId();
    const before = lines.find((l) => !l.ticked && l.unit === t.unit && nameKey(l.name) === nameKey(t.name));
    const after = toLines(applyChanges(before?.items ?? [], [{ change: { type: "add", item, ...t } }]))[0];
    const message = before ? (before.amount_milli === after.amount_milli ? `${before.name} is on the list already` : `${before.name} is now ${amountText(after)}`) : `Added ${after.name}`;
    return change([{ change: { type: "add", item, ...t } }], { message, undo: undo({ change: { type: "remove", items: [item] } }) });
  };
  /** What a meal lacks (096), at once and with one Undo. */
  const addAll = (products: (Amount & { name: string })[]): Promise<boolean> => {
    const added = products.map((p) => ({ item: newId(), ...p }));
    return change(
      added.map((a) => ({ change: { type: "add", ...a } })),
      {
        message: added.length === 1 ? `${added[0].name} is on the shopping list` : `${added.length} products are on the shopping list`,
        undo: undo({ change: { type: "remove", items: added.map((a) => a.item) } }),
      },
    );
  };
  const restore = (l: Line, seen?: ShoppingItem[]) => undo({ change: { type: "restore", items: uids(l) }, seen });
  const tick = (l: Line) => change([{ change: { type: "tick", items: uids(l) } }], { message: `${l.name} is in the basket`, undo: undo({ change: { type: "untick", items: uids(l) } }) });
  const untick = (l: Line) => change([{ change: { type: "untick", items: uids(l) } }], { message: `${l.name} is back on the list` });
  const remove = (l: Line) => change([{ change: { type: "remove", items: uids(l) } }], { message: `Removed ${l.name}`, undo: restore(l, l.items) });
  const save = (l: Line, t: Typed, section: Section) => {
    const changes: { change: Change }[] = [];
    if (t.name !== l.name || t.note !== l.note || t.unit !== l.unit || t.amount_milli !== l.amount_milli) changes.push({ change: { type: "edit", items: uids(l), ...t } });
    if (section !== l.section) changes.push({ change: { type: "section", name: t.name, section } });
    return changes.length > 0 ? change(changes) : Promise.resolve(true);
  };
  /** `put`: the lines that go into the pantry, as they were corrected. */
  const finish = async (done: Line[], put: Arrival[]) => {
    const message = put.length > 0 ? `Shopping finished, ${put.length} in the pantry` : "Shopping finished";
    const ok = await change([{ change: { type: "finish", items: done.flatMap(uids), on: localToday(), put } }], { message });
    if (ok) void qc.invalidateQueries({ queryKey: suggestionsKey(group.id) });
    return ok;
  };
  return {
    ...shared,
    list,
    /** null while nothing is known yet. */
    lines: list.data ? lines : null,
    add,
    addAll,
    tick,
    untick,
    remove,
    save,
    finish,
  };
}
export type Shopping = ReturnType<typeof useShopping>;

/** What is at home (094). The same for both layouts. */
export function usePantry(group: GroupDetail) {
  const { pantry, both, change, undo, shared } = useLists(group, "pantry");
  const lines = useMemo(() => toPackLines(both.pantry?.items ?? []), [both]);
  const on = useToday();

  const put = (t: TypedPack) => {
    const item = newId();
    return change([{ change: { type: "put", item, on, ...t } }], { message: `${t.name} is in the pantry`, undo: undo({ change: { type: "pantry_remove", items: [item] } }) });
  };
  const relist = (l: PackLine) => {
    const item = newId();
    return change([{ change: { type: "relist", items: packUids(l), item }, packs: l.packs }], {
      message: `${l.name} is on the shopping list`,
      undo: undo({ change: { type: "remove", items: [item] } }),
    });
  };
  const usedUp = (l: PackLine) => {
    const item = newId();
    const gone: Recorded = { change: { type: "used_up", items: packUids(l), item, on } };
    // What the notice says is what is predicted; the server may know of a mark that this phone does not.
    const after = applyAll(both, [gone]);
    const listed = after.items.some((r) => nameKey(r.name) === nameKey(l.name));
    return change([gone], {
      message: listed ? `${l.name} is used up and on the shopping list` : `${l.name} is used up`,
      undo: undo({ change: { type: "back", items: packUids(l) }, packs: l.packs }, { change: { type: "remove", items: [item] } }),
      action: listed ? undefined : { label: "Put on the list", run: () => void relist(l) },
    });
  };
  const leave = (l: PackLine, left: Amount & { little: boolean }, message: string) =>
    change([{ change: { type: "left", items: packUids(l), on, ...left } }], {
      message,
      undo: undo({ change: { type: "left", items: packUids(l), on, amount_milli: l.amount_milli, unit: l.unit, little: l.little } }),
    });
  /** Sent as what is left, never as "half": two people who both tap it leave half, not a quarter. */
  const halve = (l: PackLine) => {
    const left = half(l);
    return left ? leave(l, { ...left, little: false }, `${l.name}: ${amountText(left)} left`) : leave(l, { amount_milli: null, unit: "", little: true }, `${l.name}: little left`);
  };
  const opened = (l: PackLine) =>
    change([{ change: { type: "opened", items: packUids(l), opened_on: on, on } }], {
      message: `${l.name} is opened`,
      undo: undo({ change: { type: "opened", items: packUids(l), opened_on: l.opened_on, on } }),
    });
  const seen = (l: PackLine) => change([{ change: { type: "seen", items: packUids(l), on } }]);
  const remove = (l: PackLine) =>
    change([{ change: { type: "pantry_remove", items: packUids(l) } }], { message: `Removed ${l.name}`, undo: undo({ change: { type: "back", items: packUids(l) }, packs: l.packs }) });
  const save = (l: PackLine, t: TypedPack & { little: boolean; always_have: boolean }) => {
    const changes: Recorded[] = [];
    const place = t.place ?? l.place;
    if (t.name !== l.name || t.unit !== l.unit || t.amount_milli !== l.amount_milli || t.little !== l.little || place !== l.place || t.best_before !== l.best_before)
      changes.push({ change: { type: "pantry_edit", items: packUids(l), on, name: t.name, amount_milli: t.amount_milli, unit: t.unit, little: t.little, place, best_before: t.best_before } });
    if (t.always_have !== (shared.marked(t.name)?.always_have ?? false)) changes.push({ change: { type: "product", name: t.name, always_have: t.always_have } });
    return changes.length > 0 ? change(changes) : Promise.resolve(true);
  };
  const notFood = (l: PackLine) => change([{ change: { type: "product", name: l.name, food: false } }], { message: `${l.name} is not food, so it stays out of the pantry` });

  return {
    ...shared,
    pantry,
    /** null while nothing is known yet. */
    lines: pantry.data ? lines : null,
    products: both.pantry?.products ?? [],
    typical: both.pantry?.typical ?? [],
    today: on,
    put,
    usedUp,
    halve,
    opened,
    seen,
    remove,
    save,
    notFood,
  };
}
export type PantryPage = ReturnType<typeof usePantry>;

/** Both lists for checking a receipt (095). Not through the queue: it was read online, and is added at once or not at all. */
export function useReceiptLists(group: GroupDetail) {
  const qc = useQueryClient();
  const { list, pantry, both, shared } = useLists(group, "pantry");
  const ticked = useMemo(() => toLines(both.items).filter((l) => l.ticked), [both]);
  const atHome = useMemo(() => toPackLines(both.pantry?.items ?? []), [both]);
  const today = useToday();
  return {
    ...shared,
    list,
    pantry,
    ticked,
    atHome,
    today,
    confirm: async (uid: string, body: ConfirmBody): Promise<boolean> => {
      const done = await api<Schemas["ConfirmedReading"]>("POST", `/groups/${group.id}/pantry/readings/${uid}/confirm`, body);
      qc.setQueryData<ShoppingListData>(shoppingKey(group.id), (now) => newest(now, done.list));
      qc.setQueryData<PantryData>(pantryKey(group.id), (now) => newest(now, done.pantry));
      void qc.invalidateQueries({ queryKey: suggestionsKey(group.id) });
      return done.already;
    },
  };
}
export type ReceiptLists = ReturnType<typeof useReceiptLists>;
