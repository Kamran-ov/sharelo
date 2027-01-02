/**
 * Expenses on their way to the server (073, ADR 030). Every Save writes its expense here first, under an id made on the
 * device, and it leaves only when the server has answered. The server accepts an id once, so sending again is always safe.
 */
import { useSyncExternalStore } from "react";

import { ApiError, fresh, type ExpenseRow, type GroupDetail, type Me } from "../api";
import { isNoConnection, isOnline } from "./connection";
import { device, type DeviceStore } from "./deviceStore";
import type { FormValues } from "./expenseBody";
import { newId } from "./newId";
import type { Prepared } from "./receiptImage";
import type { ChosenFile } from "./receiptUploads";
import { forgetTimes } from "./savedReads";
import { sharingIds, splitGroup } from "./sharing";
import { ownName } from "./demo";

/** No answer for this long is no answer. */
export const SEND_TIMEOUT_MS = 20_000;
/** After this many answers that were errors, only every SLOW_RETRY_MS. */
export const QUICK_TRIES = 5;
export const SLOW_RETRY_MS = 5 * 60_000;

/** 084: the day's limit is reached. Asked again once an hour, one request per group: the next day begins at the server's
 *  midnight, and the operator can lift the limit any time. */
export const LIMIT_RETRY_MS = 60 * 60_000;
export const DAY_LIMIT = "limit_expenses";
export const dayIsFull = (r: Pick<Waiting, "state" | "reason">) => r.state === "error" && r.reason?.code === DAY_LIMIT;

/** A line can carry small requests and lose this one: after QUICK_MISSES tries without an answer, wait before the next. */
export const QUICK_MISSES = 2;
export const MISS_PAUSE_MS = 30_000;

/** 087: a device that has not stored the expense by then counts as refusing. The write is called off, so a second Save
 *  cannot store it twice. */
export const STORE_TIMEOUT_MS = 5_000;

export interface KeptFile {
  uploadId: string;
  prepared: Prepared;
}

export interface Waiting {
  /** The shape of this row. A newer app may have written it before an older one opens it again. */
  v: 1;
  /** Sent as `client_id`. */
  id: string;
  groupId: number;
  groupName: string;
  /** The group's currency. */
  currency: string;
  /** Me in this group, and everybody in it, when the expense was written. */
  memberId: number | null;
  memberIds: number[];
  solo: boolean;
  /** The profile that wrote it; null = a guest. */
  owner: number | null;
  values: FormValues;
  body: Record<string, unknown>;
  files: KeptFile[];
  /** Receipts were chosen, but the device had no room for them. */
  filesLost?: boolean;
  createdAt: number;
  state: "waiting" | "error" | "refused" | "deleting";
  reason?: { code: string; text: string };
  /** Answers that were errors, and when the last one came. */
  tries: number;
  lastTry?: number;
  /** A request was sent and no decision came back: the server may have it. */
  maybe: boolean;
  /** Earlier ids of this expense that may have arrived; taken back before it is sent. */
  replaces: string[];
}

export type Notice = { kind: "sent"; row: Waiting; expense: ExpenseRow } | { kind: "may-remain"; groupName: string };

// ---- what the pages see ----

interface State {
  rows: Waiting[];
  /** Being saved from an open form: the form shows them, not the list. */
  saving: ReadonlySet<string>;
  /** A request of these is running, so they cannot be changed. */
  busy: ReadonlySet<string>;
}
let state: State = { rows: [], saving: new Set(), busy: new Set() };
const listeners = new Set<() => void>();
const tellers = new Set<(n: Notice) => void>();

function put(next: Partial<State>) {
  state = { ...state, ...next };
  for (const l of listeners) l();
}
const withId = (set: ReadonlySet<string>, id: string, on: boolean) => {
  const next = new Set(set);
  if (on) next.add(id);
  else next.delete(id);
  return next;
};
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
export const snapshot = () => state;
export const useOutbox = (): State => useSyncExternalStore(subscribe, snapshot);

/** Hears what happened to rows that were sent without a form waiting for them. */
export function onNotice(tell: (n: Notice) => void): () => void {
  tellers.add(tell);
  return () => void tellers.delete(tell);
}
const tell = (n: Notice) => tellers.forEach((t) => t(n));

let channel: BroadcastChannel | null = null;

/** Once, when the app starts: reads what waits here and listens to the other tabs. */
export async function start(): Promise<void> {
  if (!device()) return;
  if (!channel && typeof BroadcastChannel !== "undefined") {
    channel = new BroadcastChannel(ownName("sharelo-outbox"));
    channel.onmessage = () => void load();
  }
  await load();
}

const byAge = (a: Waiting, b: Waiting) => a.createdAt - b.createdAt;

/** Reads are numbered: one that ends after a newer one, or that began before a clean-up, shows nothing. */
let asked = 0;
let shown = 0;

/** Reads the rows of this device again; a second tab may have changed them. */
export async function load(): Promise<void> {
  const n = ++asked;
  const rows = await device()
    ?.waiting()
    .catch(() => null);
  if (!rows || n <= shown) return;
  shown = n;
  put({ rows: rows.filter((r) => r.v === 1).sort(byAge) });
}
async function changed() {
  await load();
  channel?.postMessage("changed");
}

// ---- whose rows they are ----

type Who = Pick<Me, "profile" | "guest_memberships">;

/** Rows of an ended session stay until that person is back; nobody else sees or sends them. A guest who made an
 *  account is found by the member, which stays the same (`adopt`). */
export function isMine(row: Pick<Waiting, "owner" | "memberId">, me: Who | undefined): boolean {
  if (!me) return false;
  if (row.owner !== null) return me.profile?.id === row.owner;
  return me.profile === null && me.guest_memberships.length > 0;
}

// ---- saving ----

export type Written = Pick<Waiting, "groupId" | "groupName" | "currency" | "memberId" | "memberIds" | "solo" | "owner" | "values" | "body">;

/** What a form writes down about its group. */
export function written(group: GroupDetail, me: Who | undefined, values: FormValues, body: Record<string, unknown>): Written {
  return {
    groupId: group.id,
    groupName: group.name,
    currency: group.currency,
    memberId: group.my_member_id,
    memberIds: sharingIds(group),
    solo: group.is_solo,
    owner: me?.profile?.id ?? null,
    values,
    body,
  };
}

const row = (w: Written, files: KeptFile[]): Waiting => ({ ...w, v: 1, id: newId(), files, createdAt: Date.now(), state: "waiting", tries: 0, maybe: false, replaces: [] });

/** The expense could not be kept on this device; the message is for the person. */
export class CannotKeep extends Error {}
const NO_STORE = "There is no connection, and this browser cannot keep expenses offline.";
const NO_ROOM = "There is no room on this device for these receipts. Remove them, or save when you are online.";
const FULL = "This device is full, so the expense is not saved. Free some space, or save when you are online.";
const NOT_CHANGED = "This device did not accept the change. Try again.";
const SENT_MEANWHILE = "This expense was sent meanwhile. You find it in the list.";
const DELETED_MEANWHILE = "This expense was deleted meanwhile.";

const why = (e: unknown, files: number, otherwise: string) => ((e as Error | null)?.name === "QuotaExceededError" ? (files > 0 ? NO_ROOM : FULL) : otherwise);

/** Runs a write a person is waiting for, and calls it off when the device takes too long. */
export async function inTime<T>(write: (signal: AbortSignal) => Promise<T>): Promise<T> {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(new Error("the device did not answer")), STORE_TIMEOUT_MS);
  try {
    return await write(stop.signal);
  } finally {
    clearTimeout(timer);
  }
}

const kept = (files: ChosenFile[]): Promise<KeptFile[]> => Promise.all(files.map(async (f) => ({ uploadId: f.uploadId, prepared: await f.ready })));

/** What the form behind a Save wants to know (087). */
export interface FormBehind {
  /** The expense is stored on this device: only now may the form close. Never called in a browser without a store. */
  stored?: () => void;
  /** Can the form still show a refusal? If not, the refused expense stays in the list. */
  open?: () => boolean;
}

/**
 * Save from the add form: the stored expense, or null when it waits on this device. Throws the server's refusal, and then
 * nothing stays behind: the form still has everything.
 */
export async function save(w: Written, files: ChosenFile[], form: FormBehind = {}): Promise<ExpenseRow | null> {
  const store = device();
  const offline = !isOnline();
  if (!store) return withoutStore(w);
  // Offline the receipts must be on the device before the form closes; online they go up from memory.
  const r = row(w, offline ? await kept(files) : []);
  try {
    await inTime((signal) => store.putWaiting(r, signal));
  } catch (e) {
    if (!offline) return withoutStore(w, r.id);
    throw new CannotKeep(why(e, files.length, NO_STORE));
  }
  if (offline) {
    form.stored?.();
    pleaseKeep();
    await changed();
    void flush();
    return null;
  }
  put({ saving: withId(state.saving, r.id, true) });
  form.stored?.();
  try {
    // From here on the expense is safe. If the device fails now, it is sent at the next chance.
    const sent = await send(store, r).catch((): Sent => ({ kind: "gone" }));
    if (sent.kind === "sent") {
      await sentRow(store, r.id).catch(() => undefined);
      return sent.expense;
    }
    if (sent.kind === "refused") {
      if (form.open?.() === false) return null;
      await store.changeWaiting(r.id, () => null).catch(() => undefined);
      throw sent.error;
    }
    pleaseKeep();
    if (files.length > 0) await keepFiles(store, r.id, files);
    return null;
  } finally {
    await changed();
    put({ saving: withId(state.saving, r.id, false) });
  }
}

/** Asks the browser not to clear this away by itself. Only when something waits: Firefox asks the person. */
const pleaseKeep = () => void navigator.storage?.persist?.().catch(() => undefined);

async function keepFiles(store: DeviceStore, id: string, files: ChosenFile[]) {
  try {
    const all = await kept(files);
    await store.changeWaiting(id, (s) => ({ ...s, files: all }));
  } catch {
    await store.changeWaiting(id, (s) => ({ ...s, filesLost: true })).catch(() => undefined);
  }
}

/** The last body that was not saved in a browser without a store: the same Save again is the same expense. */
let unsaved: { key: string; id: string } | null = null;

/** No place to keep it: the form stays open, as before 073. */
async function withoutStore(w: Written, newOne: string = newId()): Promise<ExpenseRow> {
  const key = `${w.groupId} ${JSON.stringify(w.body)}`;
  const id = unsaved?.key === key ? unsaved.id : newOne;
  unsaved = { key, id };
  try {
    const expense = await fresh<ExpenseRow>("POST", `/groups/${w.groupId}/expenses/`, { ...w.body, client_id: id }, { signal: AbortSignal.timeout(SEND_TIMEOUT_MS) });
    unsaved = null;
    return expense;
  } catch (e) {
    if (e instanceof ApiError && isNoConnection(e.status, e.code)) throw new CannotKeep(NO_STORE);
    throw e;
  }
}

/** Save from the form of a waiting row. It always closes the form: from here on the list tells what happens.
 *  Decided from the stored row, not from this tab's copy: another tab may be sending it right now (087). */
export async function edit(id: string, w: Written, files: ChosenFile[]): Promise<void> {
  const store = device();
  if (!store) throw new CannotKeep(SENT_MEANWHILE);
  const fresh = row(w, await kept(files));
  const change = (old: Waiting): Waiting | undefined => {
    if (old.state === "deleting") return undefined;
    const next = { ...fresh, createdAt: old.createdAt };
    if (w.groupId !== old.groupId) return next;
    if (!old.maybe) return { ...next, id: old.id, replaces: old.replaces };
    // The old text may be on the server under the old id, where sending the new text would change nothing.
    return { ...next, replaces: [...old.replaces, old.id] };
  };
  let now: Waiting | null;
  try {
    now = await inTime((signal) => store.changeWaiting(id, change, signal));
  } catch (e) {
    throw new CannotKeep(why(e, files.length, NOT_CHANGED));
  }
  await changed();
  if (!now) throw new CannotKeep(SENT_MEANWHILE);
  if (now.state === "deleting") throw new CannotKeep(DELETED_MEANWHILE);
  void flush();
}

/** Rows open in a form are not sent under the person's hands. */
const held = new Set<string>();
export function hold(id: string): () => void {
  held.add(id);
  return () => {
    held.delete(id);
    // A round that began while the row was held has left it out.
    again();
  };
}

/** Delete of a waiting row. Throws when the device refuses, or when the expense was sent before. */
export async function remove(id: string): Promise<void> {
  const store = device();
  if (!store) return;
  let there = false;
  let now: Waiting | null;
  try {
    now = await inTime((signal) =>
      store.changeWaiting(
        id,
        (r) => {
          there = true;
          return mayBeThere(r) ? { ...r, state: "deleting" } : null;
        },
        signal,
      ),
    );
  } catch {
    throw new CannotKeep(NOT_CHANGED);
  }
  misses.delete(id);
  await changed();
  if (!there) throw new CannotKeep(SENT_MEANWHILE);
  if (now) void flush();
}

export const mayBeThere = (r: Pick<Waiting, "maybe" | "replaces">) => r.maybe || r.replaces.length > 0;

/** Sign-out and account deletion: nothing of this person stays on the device. */
export async function clearDevice(): Promise<void> {
  const empty = () => {
    shown = asked;
    put({ rows: [], saving: new Set(), busy: new Set() });
  };
  empty();
  forgetTimes();
  await device()?.eraseAll();
  empty(); // a read that began before the erasing ended
  channel?.postMessage("changed");
}

/** Rows somebody else left here, deleted by hand on the sign-in page. */
export async function deleteRows(ids: string[]): Promise<void> {
  const store = device();
  for (const id of ids) await store?.changeWaiting(id, () => null);
  await changed();
}

// ---- sending ----

type Reason = NonNullable<Waiting["reason"]>;
type Sent = { kind: "sent"; expense: ExpenseRow } | { kind: "refused"; error: ApiError } | { kind: "no answer" } | { kind: "error"; full?: Reason } | Gone;
/** Nothing was sent: another tab changed, deleted or sent this row. */
type Gone = { kind: "gone" };
type Unsent = Exclude<Sent, { kind: "sent" } | Gone>;

const quick = () => ({ signal: AbortSignal.timeout(SEND_TIMEOUT_MS) });

/**
 * An answer that decides nothing: the same request may succeed later. `csrf_failed` is an old token, which `/me` renews,
 * and the only 403 these routes give (`test_the_only_403_of_the_two_routes_is_an_old_csrf_token`); any other one would be
 * a refusal. "network" = the answer was not ours but of something in between.
 */
const undecided = (e: ApiError) =>
  e.status >= 500 || e.status === 429 || e.status === 401 || e.code === "csrf_failed" || e.code === "network" || (e.status === 409 && e.code === "conflict");

const failed = (e: unknown): Unsent => {
  if (!(e instanceof ApiError) || e.status === 0) return { kind: "no answer" };
  if (e.code === DAY_LIMIT) return { kind: "error", full: { code: e.code, text: e.detail } };
  return undecided(e) ? { kind: "error" } : { kind: "refused", error: e };
};

async function takeBack(groupId: number, ids: string[]): Promise<{ kind: "gone" } | Unsent> {
  try {
    for (const id of ids) await alone(id, () => fresh("DELETE", `/groups/${groupId}/expenses/by-client-id/${id}/`, undefined, quick()));
    return { kind: "gone" };
  } catch (e) {
    return failed(e);
  }
}

/** Requests for one expense run one after the other, in every tab: a DELETE must not overtake the POST it takes back.
 *  Whoever holds one waits only for older ids, so two can never wait for each other. */
const alone = <T>(id: string, run: () => Promise<T>): Promise<T> => (navigator.locks ? (navigator.locks.request(ownName(`sharelo-row-${id}`), run) as Promise<T>) : run());

/** One try. Writes down what is known before and after, so closing the app at any point loses nothing. */
const send = (store: DeviceStore, r: Waiting): Promise<Sent> => alone(r.id, () => sendAlone(store, r.id));

async function sendAlone(store: DeviceStore, id: string): Promise<Sent> {
  put({ busy: withId(state.busy, id, true) });
  try {
    // What is stored now, not this tab's copy: another tab may have edited, deleted or sent it.
    const before = await store.changeWaiting(id, () => undefined);
    if (!before || before.state === "deleting") return { kind: "gone" };
    if (before.replaces.length > 0) {
      const back = await takeBack(before.groupId, before.replaces);
      if (back.kind !== "gone") return await after(store, id, back, before.maybe);
      await store.changeWaiting(id, (s) => ({ ...s, replaces: s.replaces.filter((x) => !before.replaces.includes(x)) }));
    }
    // Before the request leaves: the app may be closed while it runs. This text is the one that is sent.
    const r = await store.changeWaiting(id, (s) => (s.state === "deleting" ? undefined : { ...s, maybe: true }));
    if (!r || r.state === "deleting") return { kind: "gone" };
    try {
      const expense = await fresh<ExpenseRow>("POST", `/groups/${r.groupId}/expenses/`, { ...r.body, client_id: id }, quick());
      return { kind: "sent", expense };
    } catch (e) {
      const sent = failed(e);
      // The server looks the id up before it checks anything else, so a refusal means it is not there. Only 404 comes
      // earlier: it says nothing about a request that got through before.
      const refused = (sent.kind === "refused" && sent.error.status !== 404) || (sent.kind === "error" && sent.full !== undefined);
      return await after(store, id, sent, sent.kind === "refused" || refused ? !refused && before.maybe : true);
    }
  } finally {
    put({ busy: withId(state.busy, id, false) });
  }
}

/** The server has it: the row goes, unless somebody deleted it meanwhile. Then the next round deletes it there too.
 *  False when it was not this row any more. */
async function sentRow(store: DeviceStore, id: string): Promise<boolean> {
  let mine = false;
  const left = await store.changeWaiting(id, (s) => {
    if (s.state === "deleting") return undefined;
    mine = true;
    return null;
  });
  if (left) again();
  return mine;
}

/** Another round, once the one that runs now is over. */
const again = () => void (running ?? Promise.resolve()).then(() => flush());

/** Nothing but the server's yes ends a "deleting". */
const patch = (store: DeviceStore, id: string, now: Partial<Waiting>) => store.changeWaiting(id, (s) => ({ ...s, ...now, state: s.state === "deleting" ? s.state : (now.state ?? s.state) }));

async function after<T extends Unsent>(store: DeviceStore, id: string, sent: T, maybe: boolean): Promise<T> {
  await patch(store, id, sent.kind === "refused" ? { maybe, state: "refused", reason: { code: sent.error.code, text: sent.error.detail || sent.error.code } } : { maybe });
  if (sent.kind === "error") await gotError(store, [id], sent.full);
  if (sent.kind === "no answer") misses.set(id, { n: (misses.get(id)?.n ?? 0) + 1, at: Date.now() });
  else misses.delete(id);
  return sent;
}

const NAMES_NEEDED = new Set(["equal", "half"]);

/** The split was written for other people than the group has now, and would come out differently. */
function changedPeople(r: Waiting, group: GroupDetail): string | null {
  const now = splitGroup(group).members;
  const same = now.length === r.memberIds.length && now.every((m) => r.memberIds.includes(m.id));
  if (same && group.is_solo === r.solo) return null;
  const params = r.body.params as Record<string, unknown> | undefined;
  const dependsOnThem = group.is_solo !== r.solo || NAMES_NEEDED.has(String(r.body.preset)) || (params !== undefined && "percent_payer" in params);
  if (!dependsOnThem) return null;
  const joined = now.filter((m) => !r.memberIds.includes(m.id)).map((m) => m.display_name);
  return joined.length > 0 ? `${joined.join(" and ")} joined ${group.name}. Check the split.` : `The people in ${group.name} have changed. Check the split.`;
}

export const lostAccess = (groupName: string) => `You no longer have access to ${groupName}.`;

/** Tries in a row without an answer, in this tab only. */
const misses = new Map<string, { n: number; at: number }>();
/** The browser found its network, or the person came back to the app: worth trying at once. */
export const forgetMisses = () => misses.clear();

const rested = (id: string, now: number) => {
  const m = misses.get(id);
  return !m || m.n < QUICK_MISSES || now - m.at >= MISS_PAUSE_MS;
};
const due = (r: Waiting, now: number) => {
  const waited = now - (r.lastTry ?? 0);
  if (dayIsFull(r)) return waited >= LIMIT_RETRY_MS;
  return r.state !== "refused" && rested(r.id, now) && (r.tries < QUICK_TRIES || waited >= SLOW_RETRY_MS);
};

let running: Promise<void> | null = null;

/** Sends what waits, oldest first. Safe to call at any time and from every tab. `all`: also what had errors just now. */
export function flush(all = false): Promise<void> {
  running ??= (async () => {
    try {
      if (navigator.locks) await navigator.locks.request(ownName("sharelo-outbox"), { ifAvailable: true }, async (lock) => void (lock && (await run(all))));
      else await run(all);
    } finally {
      running = null;
    }
  })();
  return running;
}

async function run(all: boolean): Promise<void> {
  const store = device();
  if (!store) return;
  await load();
  const queue = () => state.rows.filter((r) => !state.saving.has(r.id) && !held.has(r.id) && (all ? r.state !== "refused" : due(r, Date.now())));
  if (queue().length === 0) return;
  try {
    const me = await fresh<Me>("GET", "/me", undefined, quick());
    await adopt(store, me);
    /** Groups whose day is full in this round: their other new expenses get the same answer without a request. */
    const full = new Map<number, Reason>();
    for (const { id } of queue()) {
      const r = state.rows.find((x) => x.id === id); // it may have been edited or deleted meanwhile
      if (!r || !isMine(r, me)) continue;
      const same = full.get(r.groupId);
      // One that may have arrived is asked for all the same: the server knows its id and answers with it.
      if (same && r.state !== "deleting" && !mayBeThere(r)) {
        await gotError(store, [r.id], same);
        await changed();
        continue;
      }
      const answer = await groupNow(r.groupId).then(
        (group) => sendRow(store, r, group),
        async (e: unknown) => {
          if (failed(e).kind === "no answer") return "no answer" as const;
          await gotError(store, [r.id]);
          return "answered" as const;
        },
      );
      await changed();
      if (answer === "no answer") return;
      const now = state.rows.find((x) => x.id === id);
      if (now?.reason && dayIsFull(now)) full.set(r.groupId, now.reason);
    }
  } catch (e) {
    // Who is signed in is not known, so nothing was sent and everything still waits.
    if (failed(e).kind === "no answer") return;
    await gotError(store, queue().map((r) => r.id));
    await changed();
  }
}

/** The server answers, but with errors only. Said on the rows, or it would look like being offline. `full`: the day's limit,
 *  which is an answer in words and no trouble of the server (084). */
async function gotError(store: DeviceStore, ids: string[], full?: Reason) {
  for (const id of ids)
    await store.changeWaiting(id, (s) => ({ ...s, state: s.state === "deleting" ? "deleting" : "error", reason: full, tries: full ? 0 : s.tries + 1, lastTry: Date.now() }));
}

/** null = this person has no access (a group that is not theirs and one that does not exist answer the same). */
async function groupNow(id: number): Promise<GroupDetail | null> {
  try {
    return await fresh<GroupDetail>("GET", `/groups/${id}/`, undefined, quick());
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}

/** A guest's rows become the account's, when that account is the same member now. */
async function adopt(store: DeviceStore, me: Me) {
  if (!me.profile) return;
  let any = false;
  for (const r of state.rows.filter((x) => x.owner === null)) {
    const group = await groupNow(r.groupId);
    if (group?.my_member_id == null || group.my_member_id !== r.memberId) continue;
    const owner = me.profile.id;
    await store.changeWaiting(r.id, (s) => ({ ...s, owner }));
    any = true;
  }
  if (any) await changed();
}

async function sendRow(store: DeviceStore, r: Waiting, group: GroupDetail | null): Promise<"no answer" | "answered"> {
  if (r.state === "deleting") return remote(store, r, group);
  if (!group) {
    await patch(store, r.id, { state: "refused", reason: { code: "no_access", text: lostAccess(r.groupName) } });
    return "answered";
  }
  const people = changedPeople(r, group);
  if (people) {
    await patch(store, r.id, { state: "refused", reason: { code: "people_changed", text: people } });
    return "answered";
  }
  const sent = await send(store, r);
  // Not told when another tab has edited or deleted it meanwhile: what was sent is taken back.
  if (sent.kind === "sent" && (await sentRow(store, r.id))) tell({ kind: "sent", row: r, expense: sent.expense });
  return sent.kind === "no answer" ? "no answer" : "answered";
}

/** Deletes on the server what may have arrived there. */
async function remote(store: DeviceStore, r: Waiting, group: GroupDetail | null): Promise<"no answer" | "answered"> {
  const back = group ? await takeBack(r.groupId, [...r.replaces, r.id]) : null;
  if (back?.kind === "no answer") {
    await after(store, r.id, back, r.maybe);
    return "no answer";
  }
  if (back?.kind === "error") {
    await after(store, r.id, back, r.maybe);
    return "answered";
  }
  await store.changeWaiting(r.id, () => null);
  // Without access nobody here can look any more, so it is said once instead of "Deleting…" for ever.
  if (back?.kind !== "gone") tell({ kind: "may-remain", groupName: r.groupName });
  return "answered";
}
