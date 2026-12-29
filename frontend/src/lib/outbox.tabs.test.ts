// Ticket 087: two tabs of one browser. Two real instances of the outbox on one store; tab A sends while tab B changes the
// same waiting expense. Tab B's copy of the rows is as old as it was before A began, as in a browser.
import type { Me } from "../api";
import { serverAnswered } from "./connection";
import { MemoryStore, setStoreForTests } from "./deviceStore";
import type { FormValues } from "./expenseBody";
import * as tabA from "./outbox";
import type { Waiting, Written } from "./outbox";

const ME = { authenticated: true, profile: { id: 1 }, guest_memberships: [] } as unknown as Me;
const HOME = { id: 1, name: "Home", currency: "EUR", is_solo: false, my_member_id: 1, members: [{ id: 1, display_name: "Ann" }, { id: 2, display_name: "Bea" }] };
const written = (description: string): Written => ({
  groupId: 1,
  groupName: "Home",
  currency: "EUR",
  memberId: 1,
  memberIds: [1, 2],
  solo: false,
  owner: 1,
  values: { description, amountText: "12.50", currency: "EUR", date: "2026-12-27" } as FormValues,
  body: { description, amount_cents: 1250, preset: "half" },
});
const waits = (over: Partial<Waiting> = {}): Waiting => ({ ...written("old"), v: 1, id: "a", files: [], createdAt: 1, state: "waiting", tries: 0, maybe: false, replaces: [], ...over });
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

let store: MemoryStore;
let tabB: typeof tabA;
/** What the server holds: client id → description. It accepts an id once. */
let there: Map<string, string>;
let posts: string[];
/** Runs once in tab B, just before A's request or while it runs. */
let during: { when: "before the request" | "while it runs"; act: () => Promise<unknown> } | null;
let refuse: { status: number; json: unknown } | null;

beforeEach(async () => {
  store = new MemoryStore();
  setStoreForTests(store);
  vi.resetModules();
  (await import("./deviceStore")).setStoreForTests(store);
  tabB = await import("./outbox");
  expect(tabB.flush).not.toBe(tabA.flush); // really a second instance
  serverAnswered();
  there = new Map();
  posts = [];
  during = null;
  refuse = null;
  document.cookie = "csrftoken=tok";
  const now = async (when: string) => {
    if (during?.when !== when) return;
    const { act } = during;
    during = null;
    await act();
  };
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    if (url === "/api/me") return json(ME);
    if (init.method === "DELETE") {
      there.delete(url.split("/").at(-2)!);
      return new Response(null, { status: 204 });
    }
    if (init.method !== "POST") {
      await now("before the request"); // A has read the group and sends next
      return json(HOME);
    }
    const body = JSON.parse(init.body as string) as { client_id: string; description: string };
    posts.push(body.description);
    await now("while it runs");
    if (refuse) return json(refuse.json, refuse.status);
    if (!there.has(body.client_id)) there.set(body.client_id, body.description);
    return json({ id: 70, description: there.get(body.client_id) }, 201);
  });
  await store.putWaiting(waits());
  await tabA.load();
  await tabB.load();
});
afterEach(async () => {
  await tabA.clearDevice();
  setStoreForTests(null);
  vi.unstubAllGlobals();
});

/** Both tabs get their turns until nothing changes any more. */
async function settle() {
  for (let i = 0; i < 3; i++) {
    await tabA.flush(true);
    await tabB.flush(true);
  }
}

describe("test_a_change_in_another_tab_is_never_lost", () => {
  for (const when of ["before the request", "while it runs"] as const) {
    test(`edited ${when}: the server has exactly the new text`, async () => {
      during = { when, act: () => tabB.edit("a", written("new"), []) };
      await tabA.flush();
      await settle();
      expect([...there.values()]).toEqual(["new"]);
      expect(store.rows.size).toBe(0);
    });

    test(`deleted ${when}: the server has nothing`, async () => {
      during = { when, act: () => tabB.remove("a") };
      await tabA.flush();
      await settle();
      expect([...there.values()]).toEqual([]);
      expect(store.rows.size).toBe(0);
    });
  }

  test("nobody changes it: it is sent once", async () => {
    await tabA.flush();
    await settle();
    expect(posts).toEqual(["old"]);
    expect([...there.values()]).toEqual(["old"]);
  });
});

test.each([
  ["an error", { status: 500, json: { code: "server_error", detail: "boom" } }],
  ["a refusal", { status: 400, json: { code: "no_rate", detail: "no rate" } }],
])("deleted while a request runs that ends with %s: it stays deleted", async (_name, answer) => {
  await store.putWaiting(waits({ maybe: true })); // tried before without an answer, so Delete has to ask the server
  await tabA.load();
  await tabB.load();
  refuse = answer;
  during = { when: "while it runs", act: () => tabB.remove("a") };
  await tabA.flush();
  expect([...store.rows.values()].filter((r) => r.state !== "deleting")).toEqual([]);
  refuse = null;
  await settle();
  expect(posts).toEqual(["old"]);
  expect(there.size).toBe(0);
  expect(store.rows.size).toBe(0);
});

test("changed after another tab has sent it: the person is told where it is, and nothing is sent twice", async () => {
  await tabA.flush();
  await expect(tabB.remove("a")).rejects.toThrow("This expense was sent meanwhile. You find it in the list.");
  await expect(tabB.edit("a", written("new"), [])).rejects.toThrow("This expense was sent meanwhile. You find it in the list.");
  await settle();
  expect([...there.values()]).toEqual(["old"]);
});
