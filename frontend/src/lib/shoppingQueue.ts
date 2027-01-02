/**
 * Changes to shopping lists and pantries on their way to the server (093, 094, ADR 041, 042), with the safety of `outbox.ts` (073, 087): stored
 * on the device first, shown only then, sent in order, and removed only together with the answer that has them.
 */
import { useSyncExternalStore } from "react";

import { ApiError, fresh, type GroupDetail, type Me } from "../api";
import type { components } from "../api/types";
import { isNoConnection, isOnline } from "./connection";
import { device, MemoryStore, type DeviceStore, type SavedRead } from "./deviceStore";
import { ownName } from "./demo";
import { newId } from "./newId";
import { CannotKeep, inTime, isMine, lostAccess, SEND_TIMEOUT_MS } from "./outbox";
import { isNewIn094, type AnyChange, type PantryData, type Recorded } from "./pantry";
import { noteAnswer } from "./savedReads";
import type { ShoppingListData } from "./shopping";

type Answer = components["schemas"]["ShoppingChangesResult"];

/** The server takes this many in one request. */
export const BATCH = 50;
/** After this many errors or lost answers in a row, wait before the next try. */
export const QUICK_TRIES = 2;
export const PAUSE_MS = 30_000;
export const LONG_PAUSE_MS = 5 * 60_000;

export interface WaitingChange {
  /** The outbox, in every version, reads only rows with 1, and the app of 093 reads 1 and 2. So 3 is for the kinds of
   *  change that came with 094: after a rollback the older app would fail on them. */
  v: 2 | 3;
  /** Sent as the change's id. */
  id: string;
  /** The order they were made in; given by the store, so a clock set back does not matter. */
  n: number;
  groupId: number;
  groupName: string;
  /** Me in this group when it was made, and my profile (null = a guest). */
  memberId: number | null;
  owner: number | null;
  change: AnyChange;
  /** What comes back, because the last answer may not have it any more. */
  seen?: Recorded["seen"];
  packs?: Recorded["packs"];
  /** "refused": the server will not take it. "gone": an edit whose line was bought or removed meanwhile. Both stay until
   *  the person has read them, because they hold what was typed. "lost": no access to the group any more. */
  state: "waiting" | "refused" | "gone" | "lost";
  reason?: string;
}

// ---- what the pages see ----

interface State {
  rows: WaitingChange[];
  /** Per group: why the changes do not go out although the server answers. */
  trouble: Record<number, string>;
}
let state: State = { rows: [], trouble: {} };
const listeners = new Set<() => void>();
function put(next: Partial<State>) {
  state = { ...state, ...next };
  for (const l of listeners) l();
}
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
export const shoppingSnapshot = () => state;
export const useShoppingQueue = (): State => useSyncExternalStore(subscribe, shoppingSnapshot);

export const listPath = (groupId: number) => `/groups/${groupId}/shopping/`;
export const pantryPath = (groupId: number) => `/groups/${groupId}/pantry/`;

/** Hears what came with an answer; `pantry` is there only when a change can have touched it. */
type Hear = (groupId: number, list: ShoppingListData, pantry: PantryData | null) => void;
const hearers = new Set<Hear>();
export function onList(hear: Hear): () => void {
  hearers.add(hear);
  return () => void hearers.delete(hear);
}

// ---- the device ----

/** For a browser that stores nothing: kept while the page is open, and only taken online. */
let fallback = new MemoryStore();
const stores = (): DeviceStore[] => [device(), fallback].filter((s) => s !== null);
/** False: closing the page loses what still waits. */
export const keepsChanges = () => device() !== null && fallback.rows.size === 0;

let asked = 0;
let shown = 0;
export async function loadShopping(): Promise<void> {
  const n = ++asked;
  const all = await Promise.all(stores().map((s) => s.changes().catch(() => null)));
  if (all.includes(null) || n <= shown) return;
  shown = n;
  put({ rows: all.flatMap((rows) => rows ?? []).sort((a, b) => a.n - b.n) });
}

let channel: BroadcastChannel | null = null;
async function changed() {
  await loadShopping();
  channel?.postMessage("changed");
}
export async function startShopping(): Promise<void> {
  if (!channel && typeof BroadcastChannel !== "undefined") {
    channel = new BroadcastChannel(ownName("sharelo-shopping"));
    channel.onmessage = () => void loadShopping();
  }
  await loadShopping();
}

const NO_STORE = "There is no connection, and this browser cannot keep changes offline.";
const FULL = "This device is full, so this is not saved. Free some space and try again.";
const NOT_KEPT = "This device did not accept the change. Try again.";

type Who = Pick<Me, "profile" | "guest_memberships">;

/** Writes changes down, in this order and all or none. Resolves when they are safe, and only then are they shown. */
export async function record(group: Pick<GroupDetail, "id" | "name" | "my_member_id">, me: Who | undefined, changes: Recorded[]): Promise<void> {
  const rows = changes.map((c): WaitingChange => ({
    v: isNewIn094(c.change) ? 3 : 2,
    id: newId(),
    n: 0,
    groupId: group.id,
    groupName: group.name,
    memberId: group.my_member_id,
    owner: me?.profile?.id ?? null,
    ...c,
    state: "waiting",
  }));
  const store = device();
  try {
    if (!store) throw new CannotKeep(NO_STORE);
    await inTime((signal) => store.putChanges(rows, signal));
  } catch (e) {
    if (!isOnline()) throw e instanceof CannotKeep ? e : new CannotKeep((e as Error | null)?.name === "QuotaExceededError" ? FULL : NOT_KEPT);
    await fallback.putChanges(rows);
  }
  await changed();
  void flushShopping();
}

const settle = async (ids: string[], keep: WaitingChange[] = [], reads: SavedRead[] = [], epoch = 0) => {
  const [first, second] = [device(), fallback];
  if (first) await first.settleChanges(ids, keep.filter((r) => !second.rows.has(r.id)), reads, epoch);
  await second.settleChanges(ids, keep.filter((r) => second.rows.has(r.id)));
};

/** "Discard", "OK", or used otherwise ("Add it"). */
export async function dropChanges(ids: string[]): Promise<void> {
  await settle(ids);
  await changed();
}

/** "Try again" on a refused one. */
export async function retryChange(row: WaitingChange): Promise<void> {
  await settle([], [{ ...row, state: "waiting", reason: undefined }]);
  await changed();
  void flushShopping();
}

/** Sign-out and account deletion, before the device is emptied. */
export function clearShopping(): void {
  fallback = new MemoryStore();
  pauses.clear();
  shown = asked;
  put({ rows: [], trouble: {} });
  channel?.postMessage("changed");
}

/** Rows that somebody sees as theirs; everybody else sees a number. */
export const mineOf = (rows: WaitingChange[], me: Who | undefined) => rows.filter((r) => isMine(r, me));

// ---- sending ----

const pauses = new Map<number, { n: number; at: number }>();
/** The connection is back, or the person is: worth trying at once. */
export const retryShoppingNow = () => pauses.clear();

function rested(groupId: number): boolean {
  const p = pauses.get(groupId);
  if (!p || p.n < QUICK_TRIES) return true;
  return Date.now() - p.at >= (p.n < 3 * QUICK_TRIES ? PAUSE_MS : LONG_PAUSE_MS);
}
const pause = (groupId: number, trouble?: string) => {
  pauses.set(groupId, { n: (pauses.get(groupId)?.n ?? 0) + 1, at: Date.now() });
  const { [groupId]: _, ...others } = state.trouble;
  put({ trouble: trouble ? { ...others, [groupId]: trouble } : others });
};

const waitingOf = (groupId?: number) => state.rows.filter((r) => r.state === "waiting" && (groupId === undefined || r.groupId === groupId));

let running: Promise<void> | null = null;
let more = false;
/** Sends what waits. Safe to call at any time and from every tab; a change made meanwhile goes out right after. */
export function flushShopping(): Promise<void> {
  more = true;
  running ??= (async () => {
    try {
      while (more) {
        more = false;
        // One tab at a time, and the others wait: they then find what is left.
        if (navigator.locks) await navigator.locks.request(ownName("sharelo-shopping"), run);
        else await run();
      }
    } finally {
      running = null;
    }
  })();
  return running;
}

async function run(): Promise<void> {
  await loadShopping();
  for (const groupId of new Set(waitingOf().map((r) => r.groupId))) {
    let size = BATCH;
    while (isOnline() && rested(groupId)) {
      const all = waitingOf(groupId);
      // One request is one person's: a guest who became an account is the same member.
      const batch = all.filter((r) => r.memberId === all[0].memberId).slice(0, size);
      if (batch.length === 0) break;
      const next = await send(groupId, batch);
      if (next === "stop") break;
      if (next === "one by one") size = 1;
    }
  }
}

/** When they are not carried out they stay until the person has read it, because they hold what was typed. */
const HOLDS_TYPED = new Set<AnyChange["type"]>(["add", "edit", "put", "pantry_edit", "finish"]);

async function send(groupId: number, batch: WaitingChange[]): Promise<"sent" | "one by one" | "stop"> {
  const epoch = (await device()?.epoch().catch(() => 0)) ?? 0;
  try {
    const answer = await fresh<Answer>("POST", `${listPath(groupId)}changes/`, { member: batch[0].memberId, changes: batch.map((r) => ({ id: r.id, ...r.change })) }, { signal: AbortSignal.timeout(SEND_TIMEOUT_MS) });
    const became = new Map(answer.results.map((r) => [r.id, r]));
    const stay = batch.flatMap((r): WaitingChange[] => {
      const { result, code } = became.get(r.id) ?? { result: "done", code: null };
      if (!HOLDS_TYPED.has(r.change.type) || result === "done") return [];
      return [{ ...r, state: result === "gone" ? "gone" : "refused", reason: code ?? undefined }];
    });
    // Together: an app closed between the two would show a sent tick as open, or send it again.
    const at = Date.now();
    const gone = batch.filter((r) => !stay.some((s) => s.id === r.id)).map((r) => r.id);
    const reads: SavedRead[] = [{ path: listPath(groupId), body: answer.list, at }];
    if (answer.pantry) reads.push({ path: pantryPath(groupId), body: answer.pantry, at });
    await settle(gone, stay, reads, epoch);
    for (const { path } of reads) noteAnswer(path, at, false);
    for (const hear of hearers) hear(groupId, answer.list, answer.pantry ?? null);
    pauses.delete(groupId);
    if (state.trouble[groupId]) put({ trouble: Object.fromEntries(Object.entries(state.trouble).filter(([id]) => Number(id) !== groupId)) });
    await changed();
    return "sent";
  } catch (e) {
    if (!(e instanceof ApiError)) {
      pause(groupId, NOT_KEPT); // the answer could not be written down; sending again changes nothing
      return "stop";
    }
    if (e.status === 400 && batch.length > 1) return "one by one";
    if (e.status === 400) {
      await settle([], [{ ...batch[0], state: "refused", reason: e.detail || e.code }]);
      await changed();
      return "sent";
    }
    if (e.status === 404 && (await stillThem(batch[0]))) {
      const rows = waitingOf(groupId).filter((r) => r.owner === batch[0].owner);
      await settle([], rows.map((r) => ({ ...r, state: "lost", reason: lostAccess(r.groupName) })));
      await changed();
      return "sent";
    }
    if (e.code === "csrf_failed") await stillThem(batch[0]); // an old token; asking who is signed in renews it
    const answered = !isNoConnection(e.status, e.code) && e.status !== 404 && e.code !== "other_member";
    pause(groupId, answered ? (e.code === "limit_shopping" ? e.detail : "The server answered with an error.") : undefined);
    return "stop";
  }
}

/** A 404 is also what somebody else, or nobody, gets. Only for the person who made the changes it means "no access". */
async function stillThem(row: WaitingChange): Promise<boolean> {
  try {
    return isMine(row, await fresh<Me>("GET", "/me", undefined, { signal: AbortSignal.timeout(SEND_TIMEOUT_MS) }));
  } catch {
    return false;
  }
}
