// Ticket 073: the way of an expense from Save to the server, without a browser. The server here accepts an id once.
import type { GroupDetail, Me } from "../api";
import { noAnswer, serverAnswered } from "./connection";
import { MemoryStore, setStoreForTests } from "./deviceStore";
import type { FormValues } from "./expenseBody";
import { CannotKeep, clearDevice, edit, flush, forgetMisses, hold, load, onNotice, remove, save, snapshot, start, type Notice, type Waiting, type Written } from "./outbox";
import type { ChosenFile } from "./receiptUploads";

const ME = { authenticated: true, profile: { id: 1 }, guest_memberships: [] } as unknown as Me;
const people = (...names: string[]) => names.map((n, i) => ({ id: i + 1, display_name: n }));
const group = (over: Partial<GroupDetail> = {}) => ({ id: 1, name: "Home", currency: "EUR", is_solo: false, my_member_id: 1, members: people("Ann", "Bea"), ...over }) as unknown as GroupDetail;

type Fault = "cut before" | "cut after" | { status: number; json?: unknown };
let store: MemoryStore;
/** What the server holds: client id → body. */
let there: Map<string, Record<string, unknown>>;
let sent: { method: string; path: string; body: Record<string, unknown> | null }[];
let faults: ((method: string, path: string, body: Record<string, unknown> | null) => Fault | undefined)[];
let me: Me;
let groups: Record<number, GroupDetail | undefined>;
let notices: Notice[];
let stop: () => void;

const json = (body: unknown, status = 200) => new Response(typeof body === "string" ? body : JSON.stringify(body), { status });

beforeEach(async () => {
  store = new MemoryStore();
  setStoreForTests(store);
  serverAnswered();
  there = new Map();
  sent = [];
  faults = [];
  me = ME;
  groups = { 1: group(), 2: group({ id: 2, name: "Rome trip" }) };
  notices = [];
  stop = onNotice((n) => notices.push(n));
  document.cookie = "csrftoken=tok";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    const path = url.replace(/^\/api/, "");
    const method = init.method ?? "GET";
    const body = init.body ? (JSON.parse(init.body as string) as Record<string, unknown>) : null;
    sent.push({ method, path, body });
    const fault = faults.map((f) => f(method, path, body)).find(Boolean);
    if (fault === "cut before") throw new TypeError("failed to fetch");
    if (typeof fault === "object") return json(fault.json ?? "<html>", fault.status);
    const answer = server(method, path, body);
    if (fault === "cut after") throw new TypeError("connection reset");
    return answer;
  });
  await start();
});
afterEach(async () => {
  stop();
  forgetMisses();
  await clearDevice();
  setStoreForTests(null);
  serverAnswered();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function server(method: string, path: string, body: Record<string, unknown> | null): Response {
  if (path === "/me") return json(me);
  const gid = Number(/^\/groups\/(\d+)\//.exec(path)?.[1]);
  if (!groups[gid]) return json({ code: "not_found", detail: "not_found" }, 404);
  if (method === "GET") return json(groups[gid]);
  if (method === "DELETE") {
    there.delete(path.split("/").at(-2)!);
    return new Response(null, { status: 204 });
  }
  const id = body!.client_id as string;
  const known = there.has(id);
  if (!known) there.set(id, body!);
  return json({ id: 70 + [...there.keys()].indexOf(id), description: there.get(id)!.description }, known ? 200 : 201);
}

const values = (over: Partial<FormValues> = {}) => ({ description: "Mercato", amountText: "12.50", currency: "EUR", date: "2026-12-27", ...over }) as FormValues;
const w = (over: Partial<Written> = {}, body: Record<string, unknown> = {}): Written => ({
  groupId: 1,
  groupName: "Home",
  currency: "EUR",
  memberId: 1,
  memberIds: [1, 2],
  solo: false,
  owner: 1,
  values: values(),
  body: { description: "Mercato", amount_cents: 1250, preset: "half", ...body },
  ...over,
});
const posts = () => sent.filter((s) => s.method === "POST");
const rows = () => snapshot().rows;
const only = (): Waiting => {
  expect(rows()).toHaveLength(1);
  return rows()[0];
};
const isPost = (f: Fault) => (method: string) => (method === "POST" ? f : undefined);
/** Offline, then a flush that must find nothing to talk to. */
async function offlineSave(x: Written = w()) {
  faults.push(() => "cut before");
  noAnswer();
  expect(await save(x, [])).toBeNull();
  await flush();
  faults = [];
  sent = [];
}

test("a save online returns the expense and leaves nothing behind", async () => {
  expect(await save(w(), [])).toMatchObject({ id: 70 });
  expect(rows()).toEqual([]);
  expect(store.rows.size).toBe(0);
  expect(notices).toEqual([]); // the form tells it, with Undo
});

test("a save offline waits and is sent later, with one notice", async () => {
  await offlineSave();
  expect(only()).toMatchObject({ state: "waiting", maybe: false, tries: 0 });
  await flush();
  expect(there.size).toBe(1);
  expect(rows()).toEqual([]);
  expect(notices).toMatchObject([{ kind: "sent" }]);
});

test("the app closed in the middle of a save: the row is there and counts as maybe sent", async () => {
  let during: Waiting | undefined;
  faults.push((method) => {
    if (method === "POST") during = [...store.rows.values()][0];
    return undefined;
  });
  await save(w(), []);
  expect(during).toMatchObject({ maybe: true, body: { description: "Mercato" } });
});

test("a lost answer: the same id and body again, one expense", async () => {
  faults.push(isPost("cut after"));
  expect(await save(w(), [])).toBeNull();
  expect(only()).toMatchObject({ state: "waiting", maybe: true });
  expect(there.size).toBe(1);
  faults = [];
  serverAnswered();
  await flush();
  expect(there.size).toBe(1);
  expect(posts()).toHaveLength(2);
  expect(posts()[1].body).toEqual(posts()[0].body);
  expect(rows()).toEqual([]);
});

test("a refusal right after Save goes to the form, and nothing stays", async () => {
  faults.push(isPost({ status: 400, json: { code: "invalid_split", detail: "Split does not add up" } }));
  await expect(save(w(), [])).rejects.toMatchObject({ code: "invalid_split" });
  expect(rows()).toEqual([]);
  expect(store.rows.size).toBe(0);
});

test("a refusal later stays with its reason and is not tried again by itself", async () => {
  await offlineSave();
  faults.push(isPost({ status: 400, json: { code: "no_rate", detail: "no rate for USD" } }));
  await flush();
  expect(only()).toMatchObject({ state: "refused", maybe: false, reason: { code: "no_rate", text: "no rate for USD" } });
  await flush(true);
  expect(posts()).toHaveLength(1);
});

test.each([
  ["500", 500, { code: "server_error", detail: "boom" }],
  ["502 of the network in between", 502, undefined],
  ["409 conflict", 409, { code: "conflict", detail: "try again" }],
  ["429", 429, { code: "throttled", detail: "slow down" }],
  ["403 csrf_failed", 403, { code: "csrf_failed", detail: "CSRF check failed." }],
  ["403 of something in between", 403, undefined],
])("%s is an error with its count and time, tried again with the same id", async (_name, status, body) => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-27T13:05:00Z") });
  await offlineSave();
  faults.push(isPost({ status, json: body }));
  await flush();
  await flush();
  expect(only()).toMatchObject({ state: "error", tries: 2, maybe: true, lastTry: Date.now() });
  faults = [];
  await flush();
  expect(new Set(posts().map((p) => p.body!.client_id)).size).toBe(1);
  expect(there.size).toBe(1);
  expect(rows()).toEqual([]);
});

test("any other 403 is a refusal: 'Not sent' with its reason, not tried again", async () => {
  await offlineSave();
  faults.push(isPost({ status: 403, json: { code: "forbidden", detail: "You may not do this" } }));
  await flush();
  await flush(true);
  expect(only()).toMatchObject({ state: "refused", tries: 0, maybe: false, reason: { code: "forbidden", text: "You may not do this" } });
  expect(posts()).toHaveLength(1);
});

test("no answer is not an error", async () => {
  await offlineSave();
  faults.push(isPost("cut before"));
  await flush();
  expect(only()).toMatchObject({ state: "waiting", tries: 0 });
});

test("an error already before sending is said on the rows too", async () => {
  await offlineSave();
  faults.push((_m, path) => (path === "/me" ? { status: 500, json: { code: "server_error", detail: "boom" } } : undefined));
  await flush();
  expect(only()).toMatchObject({ state: "error", tries: 1, maybe: false });
  expect(posts()).toEqual([]);
});

test("after five errors only every five minutes", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-27T13:05:00Z") });
  await offlineSave();
  faults.push(isPost({ status: 500, json: { code: "server_error", detail: "boom" } }));
  for (let i = 0; i < 8; i++) await flush();
  expect(posts()).toHaveLength(5);
  vi.setSystemTime(new Date("2026-12-27T13:09:59Z"));
  await flush();
  expect(posts()).toHaveLength(5);
  vi.setSystemTime(new Date("2026-12-27T13:10:00Z"));
  await flush();
  expect(posts()).toHaveLength(6);
  await flush(true); // "Send now" does not wait
  expect(posts()).toHaveLength(7);
});

const FULL_DAY = { status: 429, json: { code: "limit_expenses", detail: "limit_expenses: 300 expenses were added today." } };

test("084: the day is full: the reason in words, one request an hour for a whole group, and all go out once it is over", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-27T10:00:00Z") });
  for (const n of [1, 2, 3]) await offlineSave(w({}, { description: `Row ${n}` }));
  faults.push(isPost(FULL_DAY));
  await flush();
  expect(rows()).toHaveLength(3);
  for (const r of rows()) expect(r).toMatchObject({ state: "error", tries: 0, maybe: false, reason: { code: "limit_expenses", text: "300 expenses were added today." } });
  expect(posts()).toHaveLength(1);

  // The app looks again every half minute. Until midnight in Rome that is 13 hours: 13 more requests, not 1,560.
  for (let half = 1; half <= 13 * 120; half++) {
    vi.setSystemTime(new Date(Date.parse("2026-12-27T10:00:00Z") + half * 30_000));
    await flush();
  }
  expect(posts()).toHaveLength(14);

  faults = [];
  vi.advanceTimersByTime(60 * 60_000);
  await flush();
  expect(rows()).toEqual([]);
  expect([...there.values()].map((b) => b.description).sort()).toEqual(["Row 1", "Row 2", "Row 3"]);
});

test("084: 'Send now' asks at once, and another error takes the reason away", async () => {
  await offlineSave();
  faults.push(isPost(FULL_DAY));
  await flush();
  await flush();
  expect(posts()).toHaveLength(1);
  faults = [isPost({ status: 500, json: { code: "server_error", detail: "boom" } })];
  await flush(true);
  expect(only()).toMatchObject({ state: "error", tries: 1 });
  expect(only().reason).toBeUndefined();
});

test("084: a save online at the limit closes the form and waits with its reason", async () => {
  faults.push(isPost(FULL_DAY));
  expect(await save(w(), [])).toBeNull();
  expect(only()).toMatchObject({ state: "error", reason: { code: "limit_expenses" }, values: { amountText: "12.50", description: "Mercato" } });
});

test("a line that loses every POST but nothing else: two tries, then one every half minute", async () => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-27T13:05:00Z") });
  await offlineSave();
  faults.push(isPost("cut before"));
  for (let i = 0; i < 6; i++) await flush();
  expect(posts()).toHaveLength(2);
  vi.advanceTimersByTime(30_000);
  await flush();
  await flush();
  expect(posts()).toHaveLength(3);
  forgetMisses(); // the browser found its network
  await flush();
  expect(posts()).toHaveLength(4);
});

async function three() {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-27T13:05:00Z") });
  for (const d of ["one", "two", "three"]) {
    vi.advanceTimersByTime(1000);
    vi.setSystemTime(Date.now() + 1000);
    await offlineSave(w({}, { description: d }));
  }
}

test.each([
  ["a refusal", { status: 400, json: { code: "x", detail: "no" } }],
  ["a server error", { status: 500, json: { code: "server_error", detail: "boom" } }],
] as [string, Fault][])("oldest first, and %s does not hold up the others", async (_name, fault) => {
  await three();
  faults.push((_m, _p, body) => (body?.description === "one" ? fault : undefined));
  await flush();
  expect(posts().map((p) => p.body!.description)).toEqual(["one", "two", "three"]);
  expect([...there.values()].map((b) => b.description)).toEqual(["two", "three"]);
  expect(only().body.description).toBe("one");
});

test("no answer ends the round: the others are not even tried", async () => {
  await three();
  faults.push(isPost("cut before"));
  await flush();
  expect(posts()).toHaveLength(1);
  expect(rows()).toHaveLength(3);
});

test("two rounds at once send each row once", async () => {
  await three();
  await Promise.all([flush(), flush(), flush()]);
  expect(posts()).toHaveLength(3);
});

// ---- edit and delete ----

async function maybeThere(arrived: boolean) {
  faults.push(isPost(arrived ? "cut after" : "cut before"));
  await save(w(), []);
  faults = [];
  sent = [];
}
const edited = w({ values: values({ amountText: "13.50" }) }, { amount_cents: 1350 });

test("editing a row that was never sent keeps its id and sends no DELETE", async () => {
  await offlineSave();
  const { id } = only();
  await edit(id, edited, []);
  await flush();
  expect([...there.keys()]).toEqual([id]);
  expect(there.get(id)).toMatchObject({ amount_cents: 1350 });
  expect(sent.some((s) => s.method === "DELETE")).toBe(false);
});

test.each([true, false])("editing after an undecided request (arrived: %s): the old id is taken back first, one expense", async (arrived) => {
  await maybeThere(arrived);
  const { id } = only();
  await edit(id, edited, []);
  await flush();
  expect(sent.filter((s) => s.method !== "GET").map((s) => s.method)).toEqual(["DELETE", "POST"]);
  expect([...there.values()]).toMatchObject([{ amount_cents: 1350 }]);
  expect(there.has(id)).toBe(false);
  expect(rows()).toEqual([]);
});

test("edited twice after lost answers: every earlier id is taken back", async () => {
  await maybeThere(true);
  faults.push((m) => (m === "DELETE" ? undefined : m === "POST" ? "cut after" : undefined));
  await edit(only().id, edited, []);
  await flush();
  expect(there.size).toBe(1);
  faults = [];
  await edit(only().id, w({}, { amount_cents: 1450 }), []);
  await flush();
  expect([...there.values()]).toMatchObject([{ amount_cents: 1450 }]);
});

test("while the DELETE for the old id gets no answer, the new text is not sent", async () => {
  await maybeThere(true);
  faults.push((m) => (m === "DELETE" ? "cut before" : undefined));
  await edit(only().id, edited, []);
  await flush();
  expect(posts()).toEqual([]);
  expect(only().replaces).toHaveLength(1);
});

test("deleting a row that was never sent asks nobody", async () => {
  await offlineSave();
  await remove(only().id);
  expect(rows()).toEqual([]);
  await flush();
  expect(sent).toEqual([]);
});

test("deleting after an undecided request: gone only when the server has said so", async () => {
  await maybeThere(true);
  faults.push((m) => (m === "DELETE" ? "cut before" : undefined));
  await remove(only().id);
  await flush();
  expect(only().state).toBe("deleting");
  faults = [];
  forgetMisses();
  await flush();
  expect(rows()).toEqual([]);
  expect(there.size).toBe(0);
  expect(posts()).toEqual([]);
});

test("a row open in a form is not sent under it", async () => {
  await offlineSave();
  const letGo = hold(only().id);
  await flush();
  expect(posts()).toEqual([]);
  letGo();
  await flush();
  expect(there.size).toBe(1);
});

test("a row sent from another tab meanwhile: the edit says so instead of vanishing", async () => {
  await offlineSave();
  const { id } = only();
  await store.changeWaiting(id, () => null);
  await load();
  await expect(edit(id, edited, [])).rejects.toBeInstanceOf(CannotKeep);
});

// ---- the checks before sending ----

test("not signed in: everything waits, nothing is called lost access", async () => {
  await offlineSave();
  me = { authenticated: false, profile: null, guest_memberships: [] } as unknown as Me;
  groups = {};
  await flush();
  expect(only()).toMatchObject({ state: "waiting", tries: 0 });
  expect(posts()).toEqual([]);
});

test("somebody else signed in: never sent in their name", async () => {
  await offlineSave();
  me = { authenticated: true, profile: { id: 9 }, guest_memberships: [] } as unknown as Me;
  await flush(true);
  expect(only().state).toBe("waiting");
  expect(posts()).toEqual([]);
});

test("no access to the group any more: the reason names it, the others are sent", async () => {
  await offlineSave();
  await offlineSave(w({ groupId: 2, groupName: "Rome trip" }));
  groups[2] = undefined;
  await flush();
  expect(only()).toMatchObject({ state: "refused", reason: { code: "no_access", text: "You no longer have access to Rome trip." } });
  expect(there.size).toBe(1);
});

test.each([
  ["half", "held back", { preset: "half" }],
  ["equal", "held back", { preset: "equal" }],
  ["percent of the payer, which the server accepts for two people only", "held back", { preset: "percentage", params: { percent_payer: 70 } }],
  ["only me", "sent", { preset: "personal" }],
  ["exact amounts", "sent", { preset: "exact", params: { cents: { 1: 1250 } } }],
  ["shares", "sent", { preset: "shares", params: { shares: { 1: 1, 2: 1 } } }],
])("somebody joined and the split is %s: %s", async (_name, outcome, body) => {
  await offlineSave(w({}, body));
  groups[1] = group({ members: people("Ann", "Bea", "Cid") as never });
  await flush();
  if (outcome === "sent") {
    expect(there.size).toBe(1);
    expect(rows()).toEqual([]);
  } else {
    expect(only()).toMatchObject({ state: "refused", reason: { code: "people_changed", text: "Cid joined Home. Check the split." } });
    expect(there.size).toBe(0);
  }
});

test("a one-person group that is shared now holds the expense back", async () => {
  await offlineSave(w({ memberIds: [1], solo: true }, { preset: undefined }));
  await flush();
  expect(only().reason?.text).toBe("Bea joined Home. Check the split.");
});

// ---- into another group ----

test.each([true, false])("fixed into another group after an undecided request (arrived: %s): new id, no DELETE, one expense there", async (arrived) => {
  await maybeThere(arrived);
  const { id } = only();
  groups[1] = undefined;
  await flush();
  expect(only()).toMatchObject({ state: "refused", maybe: true });
  sent = [];
  await edit(id, w({ groupId: 2, groupName: "Rome trip" }), []);
  await flush();
  expect(posts()).toHaveLength(1);
  expect(posts()[0].path).toBe("/groups/2/expenses/");
  expect(posts()[0].body!.client_id).not.toBe(id);
  expect(sent.some((s) => s.method === "DELETE")).toBe(false);
  expect(rows()).toEqual([]);
});

test("refused for access before anything was sent: not maybe there", async () => {
  await offlineSave();
  groups[1] = undefined;
  await flush();
  expect(only().maybe).toBe(false);
});

test("deleting a row whose group no longer answers ends, and says once what may remain", async () => {
  await maybeThere(true);
  groups[1] = undefined;
  await remove(only().id);
  await flush();
  expect(rows()).toEqual([]);
  expect(notices).toEqual([{ kind: "may-remain", groupName: "Home" }]);
});

// ---- guests ----

const GUEST = { authenticated: false, profile: null, guest_memberships: [1] } as unknown as Me;

test("a guest who makes an account keeps the rows: the member is the same", async () => {
  me = GUEST;
  await offlineSave(w({ owner: null }));
  me = ME;
  await flush();
  expect(there.size).toBe(1);
  expect(rows()).toEqual([]);
});

test("a guest's rows are not sent by an account that is another member", async () => {
  me = GUEST;
  await offlineSave(w({ owner: null }));
  me = { authenticated: true, profile: { id: 2 }, guest_memberships: [] } as unknown as Me;
  groups[1] = group({ my_member_id: 2 });
  await flush();
  expect(only().owner).toBeNull();
  expect(posts()).toEqual([]);
});

// ---- receipts, no room, no store ----

const photo = (id: string): ChosenFile => ({ uploadId: id, ready: Promise.resolve({ kind: "photo", blob: new Blob(["x"]) }) });

test("receipts wait with the expense, with their upload id", async () => {
  faults.push(() => "cut before");
  noAnswer();
  await save(w(), [photo("r1")]);
  await flush();
  expect(only().files).toMatchObject([{ uploadId: "r1", prepared: { kind: "photo" } }]);
});

test("after a lost answer online the receipts are kept too", async () => {
  faults.push(isPost("cut after"));
  await save(w(), [photo("r1")]);
  expect(only().files).toHaveLength(1);
});

test("no room offline: Save says so and nothing half-kept stays", async () => {
  noAnswer();
  store.putWaiting = async () => {
    throw new DOMException("full", "QuotaExceededError");
  };
  await expect(save(w(), [photo("r1")])).rejects.toThrow(/no room on this device for these receipts/);
  expect(rows()).toEqual([]);
});

test("online with a device that refuses: sent at once, one expense, and the form was never told that it is stored (087)", async () => {
  store.putWaiting = async () => {
    throw new DOMException("no", "UnknownError");
  };
  const stored = vi.fn();
  expect(await save(w(), [], { stored })).toMatchObject({ id: 70 });
  expect(there.size).toBe(1);
  expect(stored).not.toHaveBeenCalled();
  expect(store.rows.size).toBe(0);
});

test.each([true, false])("the form is told once the expense is stored, before anything is sent (online: %s) (087)", async (online) => {
  if (!online) {
    faults.push(() => "cut before");
    noAnswer();
  }
  const stored = vi.fn(() => {
    expect(store.rows.size).toBe(1);
    expect(posts()).toEqual([]);
  });
  await save(w(), [], { stored });
  expect(stored).toHaveBeenCalledTimes(1);
});

test("the device fails after it has stored the expense: it waits, and is not offered to be typed again (087)", async () => {
  const change = store.changeWaiting;
  store.changeWaiting = async () => {
    throw new DOMException("no", "UnknownError");
  };
  expect(await save(w(), [])).toBeNull();
  store.changeWaiting = change;
  await flush();
  expect(there.size).toBe(1);
});

test("a read of the device that ends after a newer one shows nothing old (087)", async () => {
  await store.putWaiting({ ...w(), v: 1, id: "a", files: [], createdAt: 1, state: "waiting", tries: 0, maybe: false, replaces: [] });
  const read = store.waiting;
  let late!: () => void;
  const old = await read();
  store.waiting = async () => {
    await new Promise<void>((r) => (late = r));
    return old;
  };
  const slow = load();
  store.waiting = read;
  await store.putWaiting({ ...w(), v: 1, id: "b", files: [], createdAt: 2, state: "waiting", tries: 0, maybe: false, replaces: [] });
  await load();
  late();
  await slow;
  expect(rows().map((r) => r.id)).toEqual(["a", "b"]);
});

test("no room for the receipts after a lost answer: the expense waits and says what is missing", async () => {
  faults.push(isPost("cut after"));
  const change = store.changeWaiting;
  store.changeWaiting = (id, to) =>
    change(id, (s) => {
      const next = to(s);
      if (next && next.files.length > 0) throw new DOMException("full", "QuotaExceededError");
      return next;
    });
  await save(w(), [photo("r1")]);
  expect(only()).toMatchObject({ filesLost: true, files: [] });
});

test("a browser that keeps nothing: online as before, offline it says so, and the same Save again is one expense", async () => {
  setStoreForTests(null);
  expect(await save(w(), [])).toMatchObject({ id: 70 });
  faults.push(isPost("cut after"));
  await expect(save(w({}, { description: "tea" }), [])).rejects.toThrow(/cannot keep expenses offline/);
  faults = [];
  await save(w({}, { description: "tea" }), []);
  expect(there.size).toBe(2); // Mercato and tea, not tea twice
  await save(w({}, { description: "tea" }), []);
  expect(there.size).toBe(3); // a second tea after a saved one is a second tea
});

test("a row of a newer app version is left alone", async () => {
  await store.putWaiting({ ...w(), v: 2, id: "new", files: [], createdAt: 1, state: "waiting", tries: 0, maybe: false, replaces: [] } as unknown as Waiting);
  await load();
  await flush();
  expect(rows()).toEqual([]);
  expect(store.rows.has("new")).toBe(true);
  expect(posts()).toEqual([]);
});

test("the clean-up during a request: the row does not come back", async () => {
  await offlineSave();
  faults.push((m) => {
    if (m !== "POST") return undefined;
    void clearDevice();
    return { status: 500, json: { code: "server_error", detail: "boom" } };
  });
  await flush();
  expect(store.rows.size).toBe(0);
  expect(rows()).toEqual([]);
});

test("an expense written before somebody's access ended is held back, not split another way (076)", async () => {
  const people = (status: string) => [1, 2, 3].map((id) => ({ id, display_name: `P${id}`, status: id === 3 ? status : "joined" })) as unknown as GroupDetail["members"];
  groups[1] = group({ members: people("joined") });
  await offlineSave(w({ memberIds: [1, 2, 3] }, { preset: "equal" }));
  groups[1] = group({ members: people("ended") });
  serverAnswered();
  await flush();
  expect(posts()).toEqual([]);
  expect(only().reason?.text).toBe("The people in Home have changed. Check the split.");
  // One written afterwards, for the two who are left, goes out.
  await offlineSave(w({ memberIds: [1, 2] }, { preset: "half" })).catch(() => undefined);
  serverAnswered();
  await flush();
  expect(posts()).toHaveLength(1);
});
