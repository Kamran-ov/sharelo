// Ticket 093: two tabs of one browser, two real instances of the queue on one store, as outbox.tabs.test.ts has for
// expenses. Tab B makes a change while the request of tab A runs.
import type { GroupDetail, Me } from "../api";
import { serverAnswered } from "./connection";
import { MemoryStore, setStoreForTests } from "./deviceStore";
import { applyChanges, type Change, type ShoppingItem } from "./shopping";
import * as tabA from "./shoppingQueue";

const ME = { authenticated: true, profile: { id: 1 }, guest_memberships: [] } as unknown as Me;
const HOME = { id: 1, name: "Home", my_member_id: 11 } as GroupDetail;
type Sent = Change & { id: string };

let store: MemoryStore;
let tabB: typeof tabA;
let list: ShoppingItem[];
let done: string[];
let requests: Sent[][];
let atOnce: number;
let most: number;
let during: (() => Promise<unknown>) | null;

/** The browser's lock: one holder at a time over all tabs. */
function locks() {
  let last: Promise<unknown> = Promise.resolve();
  return { request: (_: string, run: () => Promise<unknown>) => (last = last.then(run, run)) };
}

beforeEach(async () => {
  store = new MemoryStore();
  setStoreForTests(store);
  vi.resetModules();
  (await import("./deviceStore")).setStoreForTests(store);
  tabB = await import("./shoppingQueue");
  expect(tabB.flushShopping).not.toBe(tabA.flushShopping); // really a second instance
  serverAnswered();
  [list, done, requests, atOnce, most, during] = [[], [], [], 0, 0, null];
  document.cookie = "csrftoken=tok";
  vi.stubGlobal("fetch", async (_: string, init: RequestInit) => {
    const { changes } = JSON.parse(init.body as string) as { changes: Sent[] };
    requests.push(changes);
    most = Math.max(most, ++atOnce);
    const act = during;
    during = null;
    await act?.();
    await new Promise((r) => setTimeout(r, 5));
    for (const change of changes) {
      if (done.includes(change.id)) continue;
      done.push(change.id);
      list = applyChanges(list, [{ change }]);
    }
    atOnce--;
    return new Response(JSON.stringify({ results: changes.map((c) => ({ id: c.id, result: "done", code: null })), list: { revision: done.length, items: list } }), { status: 200 });
  });
});
afterEach(() => {
  tabA.clearShopping();
  setStoreForTests(null);
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "locks");
});

const add: { change: Change } = { change: { type: "add", item: "m", name: "Milk" } };
const tick: { change: Change } = { change: { type: "tick", items: ["m"] } };

describe.each([["with Web Locks", true], ["in a browser without them", false]])("%s", (_, locked) => {
  beforeEach(() => {
    if (locked) Object.defineProperty(navigator, "locks", { configurable: true, value: locks() });
  });

  test("a change of the other tab during a request is neither lost nor done twice", async () => {
    during = () => tabB.record(HOME, ME, [tick]);
    await tabA.record(HOME, ME, [add]);
    await Promise.all([tabA.flushShopping(), tabB.flushShopping()]);
    await Promise.all([tabA.flushShopping(), tabB.flushShopping()]);
    expect(list).toMatchObject([{ name: "Milk", ticked: true }]);
    expect(done).toHaveLength(2);
    expect(store.rows.size).toBe(0);
    if (locked) expect([most, requests.map((r) => r.map((c) => c.type))]).toEqual([1, [["add"], ["tick"]]]);
  });
});
