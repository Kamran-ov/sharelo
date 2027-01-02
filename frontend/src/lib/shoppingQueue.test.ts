// Ticket 093: the way of a change from the tap to the server, without a browser. The server here carries out an id once.
import type { GroupDetail, Me } from "../api";
import { noAnswer, serverAnswered } from "./connection";
import { MemoryStore, setStoreForTests } from "./deviceStore";
import { CannotKeep, clearDevice, flush, load, snapshot, STORE_TIMEOUT_MS, type Waiting } from "./outbox";
import { signOut } from "./push";
import { applyAll, type AnyChange } from "./pantry";
import { applyChanges, type Change, type ShoppingItem, type ShoppingListData } from "./shopping";
import { BATCH, clearShopping, dropChanges, flushShopping, keepsChanges, listPath, loadShopping, mineOf, onList, pantryPath, PAUSE_MS, record, retryChange, retryShoppingNow, shoppingSnapshot, startShopping, type WaitingChange } from "./shoppingQueue";

const ME = { authenticated: true, profile: { id: 1 }, guest_memberships: [] } as unknown as Me;
const HOME = { id: 1, name: "Home", my_member_id: 11 } as GroupDetail;
const ROME = { id: 2, name: "Rome", my_member_id: 21 } as GroupDetail;

type Fault = "cut before" | "cut after" | { status: number; json?: unknown };
type Body = { member: number; changes: (Change & { id: string })[] };
let store: MemoryStore;
let lists: Map<number, ShoppingItem[]>;
let revision: number;
let done: Set<string>;
let posts: { groupId: number; body: Body }[];
let faults: ((groupId: number, body: Body) => Fault | undefined)[];
let results: (c: Change & { id: string }) => { result: string; code: string | null };
let me: Me;

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const rows = () => shoppingSnapshot().rows;
const add = (name: string, item = name): { change: Change } => ({ change: { type: "add", item, name } });
const tick = (...items: string[]): { change: Change } => ({ change: { type: "tick", items } });
const names = (groupId = 1) => (lists.get(groupId) ?? []).map((r) => (r.ticked ? `${r.name} ✓` : r.name));
const sentTypes = () => posts.map((p) => p.body.changes.map((c) => c.type));
const savedList = () => store.reads.get(listPath(1))?.body as ShoppingListData | undefined;

beforeEach(async () => {
  store = new MemoryStore();
  setStoreForTests(store);
  serverAnswered();
  lists = new Map();
  revision = 0;
  done = new Set();
  posts = [];
  faults = [];
  results = () => ({ result: "done", code: null });
  me = ME;
  document.cookie = "csrftoken=tok";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const path = url.replace(/^\/api/, "");
    if (path === "/me") return json(me);
    const groupId = Number(/^\/groups\/(\d+)\/shopping\/changes\/$/.exec(path)?.[1]);
    if (!groupId) return json({}, 200);
    const body = JSON.parse(init.body as string) as Body;
    posts.push({ groupId, body });
    const fault = faults.map((f) => f(groupId, body)).find(Boolean);
    if (fault === "cut before") throw new TypeError("failed to fetch");
    if (typeof fault === "object") return json(fault.json ?? {}, fault.status);
    const became = body.changes.map((c) => ({ id: c.id, ...results(c) }));
    for (const [i, change] of body.changes.entries()) {
      if (became[i].result !== "done" || done.has(change.id)) continue;
      done.add(change.id);
      revision++;
      lists.set(groupId, applyAll({ items: lists.get(groupId) ?? [] }, [{ change }]).items);
    }
    if (fault === "cut after") throw new TypeError("connection reset");
    return json({ results: became, list: { revision, items: lists.get(groupId) ?? [] } });
  });
  await startShopping();
});
afterEach(async () => {
  clearShopping();
  await clearDevice();
  setStoreForTests(null);
  serverAnswered();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function offline(...changes: { change: Change }[]) {
  noAnswer();
  for (const c of changes) await record(HOME, ME, [c]);
  expect(posts).toEqual([]);
}
async function online() {
  serverAnswered();
  retryShoppingNow();
  await flushShopping();
}

// ---- the way out ----

test("online a change is on the server at once and nothing stays behind", async () => {
  await record(HOME, ME, [add("Milk")]);
  await flushShopping();
  expect(names()).toEqual(["Milk"]);
  expect(rows()).toEqual([]);
  expect(store.rows.size).toBe(0);
});

test("offline changes wait on the device and arrive in the order they were made, once", async () => {
  await offline(add("Milk"), tick("Milk"), add("Bread"), { change: { type: "untick", items: ["Milk"] } });
  expect(store.rows.size).toBe(4);
  await online();
  expect(sentTypes()).toEqual([["add", "tick", "add", "untick"]]);
  expect(names()).toEqual(["Milk", "Bread"]);
  expect(rows()).toEqual([]);
});

test("an app that is closed and opened again still has them", async () => {
  await offline(add("Milk"), tick("Milk"));
  clearShopping(); // the page is gone, the device is not
  expect(rows()).toEqual([]);
  await startShopping();
  expect(rows().map((r) => r.change.type)).toEqual(["add", "tick"]);
  await online();
  expect(names()).toEqual(["Milk ✓"]);
});

test("a clock that is set back does not change the order", async () => {
  vi.useFakeTimers({ now: new Date("2027-01-02T12:00:00Z"), toFake: ["Date"] });
  await offline(add("Milk"));
  vi.setSystemTime(new Date("2026-01-01T00:00:00Z"));
  await record(HOME, ME, [tick("Milk")]);
  await online();
  expect(names()).toEqual(["Milk ✓"]);
});

test("a lost answer is asked for again with the same ids, and nothing happens twice", async () => {
  await offline(add("Milk"), tick("Milk"));
  faults = [() => "cut after"];
  await online();
  expect(names()).toEqual(["Milk ✓"]);
  expect(rows()).toHaveLength(2);
  faults = [];
  // Somebody else has taken it out of the basket meanwhile.
  lists.set(1, applyChanges(lists.get(1)!, [{ change: { type: "untick", items: ["Milk"] } }]));
  await online();
  expect(posts[1].body).toEqual(posts[0].body);
  expect(names()).toEqual(["Milk"]);
  expect(rows()).toEqual([]);
});

test("more than one request takes goes out in several, in order", async () => {
  noAnswer();
  await record(HOME, ME, Array.from({ length: BATCH + 1 }, (_, i) => add(`P${i}`)));
  await online();
  expect(posts.map((p) => p.body.changes.length)).toEqual([BATCH, 1]);
  expect(names()).toEqual(Array.from({ length: BATCH + 1 }, (_, i) => `P${i}`));
});

test("a change made while another is on its way goes out after it", async () => {
  let release = () => {};
  const real = globalThis.fetch;
  let first = true;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (first) {
      first = false;
      await new Promise<void>((r) => (release = r));
    }
    return real(url, init);
  });
  await record(HOME, ME, [add("Milk")]);
  await record(HOME, ME, [tick("Milk")]);
  expect(posts).toHaveLength(0);
  release();
  await flushShopping();
  expect(sentTypes()).toEqual([["add"], ["tick"]]);
  expect(names()).toEqual(["Milk ✓"]);
});

test("groups do not wait for each other", async () => {
  noAnswer();
  await record(HOME, ME, [add("Milk")]);
  await record(ROME, ME, [add("Bread")]);
  faults = [(g) => (g === 1 ? { status: 500 } : undefined)];
  await online();
  expect([names(1), names(2)]).toEqual([[], ["Bread"]]);
  expect(rows().map((r) => r.groupId)).toEqual([1]);
  expect(shoppingSnapshot().trouble).toEqual({ 1: "The server answered with an error." });
});

// ---- what stays for offline reading ----

test("the list of the answer is saved together with the removal, so a tick is not open again offline", async () => {
  await record(HOME, ME, [add("Milk"), tick("Milk")]);
  await flushShopping();
  expect(savedList()).toMatchObject({ revision: 2, items: [{ name: "Milk", ticked: true }] });
});

test("an older answer that arrives late does not replace the saved list", async () => {
  await record(HOME, ME, [add("Milk"), tick("Milk")]);
  await flushShopping();
  const path = listPath(1);
  await store.saveRead({ path, body: { revision: 1, items: [] }, at: Date.now() }, 0);
  expect(savedList()?.revision).toBe(2);
  await store.saveRead({ path, body: { revision: 3, items: [] }, at: Date.now() }, 0);
  expect(savedList()?.revision).toBe(3);
  // A database that was restored from a backup begins again with smaller ones.
  await store.saveRead({ path, body: { revision: 1, items: [] }, at: Date.now() + 61_000 }, 0);
  expect(savedList()?.revision).toBe(1);
});

test("every list that comes with an answer is told", async () => {
  const heard: number[] = [];
  const stop = onList((groupId, list) => heard.push(groupId, list.revision));
  await record(HOME, ME, [add("Milk")]);
  await flushShopping();
  stop();
  expect(heard).toEqual([1, 1]);
});

test("nothing of the time before a clean-up is written after it", async () => {
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const answer = await real(url, init);
    if (url.includes("shopping")) await clearDevice(); // signed out while the request ran
    return answer;
  });
  await record(HOME, ME, [add("Milk")]);
  await flushShopping();
  expect(store.reads.size).toBe(0);
});

// ---- answers that are no yes ----

test("a refused product stays with its reason, the others go out, and it can be tried again or dropped", async () => {
  results = (c) => (c.type === "add" && c.name === "Milk" ? { result: "refused", code: "list_full" } : { result: "done", code: null });
  await record(HOME, ME, [add("Salt"), add("Milk"), add("Bread")]);
  await flushShopping();
  expect(names()).toEqual(["Salt", "Bread"]);
  expect(rows()).toMatchObject([{ state: "refused", reason: "list_full" }]);
  posts = [];
  await online();
  expect(posts).toEqual([]); // not by itself
  results = () => ({ result: "done", code: null });
  await retryChange(rows()[0]);
  await flushShopping();
  expect(names()).toEqual(["Salt", "Bread", "Milk"]);
  expect(rows()).toEqual([]);
});

test("an edit of a line that is gone stays until it was read; a tick that found nothing does not", async () => {
  results = () => ({ result: "gone", code: null });
  await record(HOME, ME, [{ change: { type: "edit", items: ["x"], name: "Oat milk" } }, tick("x")]);
  await flushShopping();
  expect(rows()).toMatchObject([{ state: "gone", change: { name: "Oat milk" } }]);
  await dropChanges([rows()[0].id]);
  expect(rows()).toEqual([]);
});

test("one that the server cannot read does not keep the others", async () => {
  faults = [(_, body) => (body.changes.some((c) => c.type === "add" && c.name === "bad") ? { status: 400, json: { code: "invalid", detail: "changes: bad" } } : undefined)];
  await offline(add("Milk"), add("bad"), add("Bread"));
  await online();
  expect(names()).toEqual(["Milk", "Bread"]);
  expect(rows()).toMatchObject([{ state: "refused", reason: "changes: bad" }]);
});

test("without access to the group the changes say so and are not sent again", async () => {
  faults = [() => ({ status: 404, json: { code: "not_found" } })];
  await offline(add("Milk"), add("Bread"));
  await online();
  expect(rows().map((r) => [r.state, r.reason])).toEqual([["lost", "You no longer have access to Home."], ["lost", "You no longer have access to Home."]]);
  posts = [];
  await online();
  expect(posts).toEqual([]);
});

test.each([
  ["somebody else", { profile: { id: 9 }, guest_memberships: [] }],
  ["nobody", { profile: null, guest_memberships: [] }],
])("a 404 for %s keeps the changes for the person who made them", async (_, who) => {
  faults = [() => ({ status: 404, json: { code: "not_found" } })];
  await offline(add("Milk"));
  me = who as unknown as Me;
  await online();
  expect(rows()).toMatchObject([{ state: "waiting" }]);
  expect(mineOf(rows(), me)).toEqual([]);
  me = ME;
  faults = [];
  await online();
  expect(names()).toEqual(["Milk"]);
});

test("changes of another member wait without a word", async () => {
  faults = [() => ({ status: 409, json: { code: "other_member" } })];
  await offline(add("Milk"));
  await online();
  expect(rows()).toMatchObject([{ state: "waiting" }]);
  expect(shoppingSnapshot().trouble).toEqual({});
});

test("the day's limit is said and the changes wait", async () => {
  faults = [() => ({ status: 429, json: { code: "limit_shopping", detail: "limit_shopping: The list was changed 2,000 times today." } })];
  await record(HOME, ME, [add("Milk")]);
  await flushShopping();
  expect(shoppingSnapshot().trouble).toEqual({ 1: "The list was changed 2,000 times today." });
  expect(rows()).toMatchObject([{ state: "waiting" }]);
  faults = [];
  await online();
  expect(shoppingSnapshot().trouble).toEqual({});
  expect(rows()).toEqual([]);
});

test("after two errors the next try waits", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  faults = [() => ({ status: 500 })];
  await offline(add("Milk"));
  serverAnswered();
  for (let i = 0; i < 4; i++) await flushShopping();
  expect(posts).toHaveLength(2);
  vi.setSystemTime(Date.now() + PAUSE_MS);
  await flushShopping();
  expect(posts).toHaveLength(3);
});

// ---- a device that does not take it ----

test("a full device offline: nothing is shown as done, and the reason is said", async () => {
  noAnswer();
  store.putChanges = () => Promise.reject(Object.assign(new Error(), { name: "QuotaExceededError" }));
  await expect(record(HOME, ME, [tick("Milk")])).rejects.toThrow(/full/);
  expect(rows()).toEqual([]);
});

test("a device that does not answer within 5 seconds is given up", async () => {
  vi.useFakeTimers();
  noAnswer();
  store.putChanges = (_, signal) => new Promise((_ok, no) => signal!.addEventListener("abort", () => no(signal!.reason as Error)));
  const saved = expect(record(HOME, ME, [tick("Milk")])).rejects.toThrow(CannotKeep);
  await vi.advanceTimersByTimeAsync(STORE_TIMEOUT_MS);
  await saved;
  expect(rows()).toEqual([]);
});

test("a browser that stores nothing works online, and says offline that it cannot", async () => {
  setStoreForTests(null);
  await record(HOME, ME, [add("Milk")]);
  await flushShopping();
  expect(names()).toEqual(["Milk"]);
  expect(keepsChanges()).toBe(false);
  noAnswer();
  await expect(record(HOME, ME, [add("Bread")])).rejects.toThrow(/cannot keep/);
});

test("without a store a change whose answer was lost goes out again while the page is open", async () => {
  setStoreForTests(null);
  faults = [() => "cut before"];
  await record(HOME, ME, [add("Milk")]);
  await flushShopping();
  expect(rows()).toHaveLength(1);
  faults = [];
  await online();
  expect(names()).toEqual(["Milk"]);
});

// ---- beside the waiting expenses ----

const expense = (over: Partial<Waiting> = {}) => ({ v: 1, id: "e", groupId: 1, groupName: "Home", memberId: 11, memberIds: [11], owner: 1, values: { description: "Mercato" }, body: {}, files: [], createdAt: 1, state: "refused", tries: 0, maybe: false, replaces: [], ...over }) as unknown as Waiting;

test("the outbox neither shows, sends nor changes them, and they leave its expenses alone", async () => {
  await store.putWaiting(expense());
  await offline(add("Milk"), tick("Milk"));
  const before = structuredClone([...store.rows.values()]);
  await load();
  expect(snapshot().rows.map((r) => r.id)).toEqual(["e"]);
  serverAnswered();
  await flush(true);
  expect(posts).toEqual([]);
  expect([...store.rows.values()]).toEqual(before);
  await online();
  expect([...store.rows.values()]).toEqual([expense()]);
  await loadShopping();
  expect(snapshot().rows).toHaveLength(1);
});

test("signing out leaves nothing of them on the device", async () => {
  await offline(add("Milk"));
  serverAnswered();
  faults = [() => ({ status: 500 })];
  await signOut();
  expect([rows(), store.rows.size, store.reads.size]).toEqual([[], 0, 0]);
});

// ---- the pantry (094) ----

const NEW_KINDS: AnyChange[] = [
  { type: "put", item: "p", name: "Salt", on: "2026-12-30" },
  { type: "used_up", items: ["p"], item: "x", on: "2026-12-30" },
  { type: "relist", items: ["p"], item: "x" },
  { type: "back", items: ["p"] },
  { type: "pantry_remove", items: ["p"] },
  { type: "left", items: ["p"], little: true, on: "2026-12-30" },
  { type: "opened", items: ["p"], opened_on: null, on: "2026-12-30" },
  { type: "seen", items: ["p"], on: "2026-12-30" },
  { type: "pantry_edit", items: ["p"], name: "Salt", on: "2026-12-30" },
  { type: "product", name: "Salt", food: false },
];

test("a pantry change is not seen by what 093 reads", async () => {
  const finish: AnyChange = { type: "finish", items: ["Milk"], on: "2026-12-30", put: [] };
  noAnswer();
  await record(HOME, ME, [add("Milk"), tick("Milk"), { change: finish }, ...NEW_KINDS.map((change) => ({ change }))]);
  const all = [...store.rows.values()] as unknown as WaitingChange[];
  // The filter of `deviceStore.changes` in 093. Its `applyChanges` fails on a kind that has no `items`.
  const seenBy093 = all.filter((r) => r.v === 2);
  expect(seenBy093.map((r) => r.change.type)).toEqual(["add", "tick", "finish"]);
  expect(applyChanges([], seenBy093 as never)).toEqual([]);
  expect(all.filter((r) => r.v === 3).map((r) => r.change)).toEqual(NEW_KINDS);
  // Today's app has them all, in the order they were made.
  expect(rows().map((r) => r.change.type)).toEqual(["add", "tick", "finish", ...NEW_KINDS.map((c) => c.type)]);
  expect(rows().map((r) => r.n)).toEqual(all.map((_, i) => i + 1));
});

test("both lists of an answer are saved together with the removal", async () => {
  const pantry = { revision: 7, items: [], products: [], typical: [] };
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const r = await real(url, init);
    return url.endsWith("/changes/") ? json({ ...((await r.json()) as object), pantry }) : r;
  });
  const settled = vi.spyOn(store, "settleChanges");
  const heard: unknown[] = [];
  const stop = onList((_, __, home) => void heard.push(home));
  await record(HOME, ME, [{ change: NEW_KINDS[0] }]);
  await flushShopping();
  stop();
  const writes = settled.mock.calls.filter(([gone]) => gone.length > 0);
  expect(writes).toHaveLength(1);
  expect(writes[0][2]!.map((r) => r.path)).toEqual([listPath(1), pantryPath(1)]);
  expect(store.reads.get(pantryPath(1))?.body).toEqual(pantry);
  expect([store.rows.size, heard]).toEqual([0, [pantry]]);
});

test.each(["put", "pantry_edit", "finish"] as const)("a refused %s stays, because it holds what was typed", async (type) => {
  results = (c) => (c.type === type ? { result: "refused", code: "invalid_name" } : { result: "done", code: null });
  const typed = type === "finish" ? ({ type, items: ["Milk"], on: "2026-12-30", put: [] } as AnyChange) : NEW_KINDS.find((c) => c.type === type)!;
  await record(HOME, ME, [{ change: typed }, { change: { type: "seen", items: ["p"], on: "2026-12-30" } }]);
  await flushShopping();
  expect(rows().map((r) => [r.change.type, r.state, r.reason])).toEqual([[type, "refused", "invalid_name"]]);
});

test("rows written by a newer app are left alone", async () => {
  store.rows.set("new", { v: 4, id: "new" } as unknown as Waiting);
  await online();
  expect(rows()).toEqual([]);
  await record(HOME, ME, [add("Milk")]);
  await flushShopping();
  expect([...store.rows.keys()]).toEqual(["new"]);
  expect((rows() as WaitingChange[]).length).toBe(0);
});
