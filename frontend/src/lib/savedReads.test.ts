// Ticket 073: which answers stay on the device, and when a saved one is shown.
import { renderHook } from "@testing-library/react";

import { api, PATIENCE_MS } from "../api";
import { isNoConnection, isOnline, noAnswer, serverAnswered } from "./connection";
import { MAX_READ_AGE_MS, MAX_READS, MemoryStore, setStoreForTests, surplus } from "./deviceStore";
import { clearDevice } from "./outbox";
import { isKept, useAsOf } from "./savedReads";

const BAL = "/groups/1/balances/";
const ME = { authenticated: true, profile: { id: 1 }, guest_memberships: [] };
let store: MemoryStore;
let reply: (path: string) => Response | Promise<Response>;
const json = (body: unknown, status = 200) => new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
const settle = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  store = new MemoryStore();
  setStoreForTests(store);
  serverAnswered();
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
    Promise.race([
      Promise.resolve(reply(url.replace(/^\/api/, ""))),
      new Promise<never>((_, no) => init?.signal?.addEventListener("abort", () => no(new DOMException("aborted", "AbortError")))),
    ]),
  );
});
afterEach(() => {
  setStoreForTests(null);
  serverAnswered();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
const cut = () => {
  throw new TypeError("failed to fetch");
};

test("what is kept and what never is", () => {
  for (const p of ["/me", "/groups/", "/groups/1/", "/categories/?group=1", BAL, "/groups/1/expenses/?page=1", "/groups/1/expenses/?page=2&sort=-amount", "/groups/1/descriptions/", "/groups/1/analytics/?by=month&from=2026-12-01", "/home/analytics/trip/3/?by=category"])
    expect([p, isKept(p)]).toEqual([p, true]);
  for (const p of ["/groups/1/bank-rows/?state=pending", "/groups/1/bank-imports/4/", "/bank-formats/", "/account/own-names/", "/account/delete", "/groups/1/expenses/?q=secret&page=1", "/groups/1/descriptions/?text=rent", "/groups/1/expenses/5/receipts/x/", "/groups/1/expenses/export/?file=csv", "/join/tok/", "/splitwise/people/", "/groups/1/budgets/", "/unknown/"])
    expect([p, isKept(p)]).toEqual([p, false]);
});

test("a bank address is never written", async () => {
  reply = () => json({ rows: [] });
  await api("GET", "/groups/1/bank-rows/");
  await settle();
  expect(store.reads.size).toBe(0);
});

test.each([
  ["no answer", cut],
  ["502 of the network in between", () => json("<html>", 502)],
  ["524", () => json("<html>", 524)],
])("the saved answer is shown on: %s", async (_name, fault) => {
  reply = () => json({ net: 5 });
  await api("GET", BAL);
  await settle();
  reply = fault;
  expect(await api("GET", BAL)).toEqual({ net: 5 });
  expect(isOnline()).toBe(false);
});

test.each([400, 403, 404, 500, 503])("an answer of the server is an answer: %s of ours shows its error", async (status) => {
  reply = () => json({ net: 5 });
  await api("GET", BAL);
  await settle();
  reply = () => json({ code: "x", detail: "said so" }, status);
  await expect(api("GET", BAL)).rejects.toMatchObject({ status, detail: "said so" });
  expect(isOnline()).toBe(true);
});

test("online the fresh answer comes, never the saved one first", async () => {
  reply = () => json({ net: 5 });
  await api("GET", BAL);
  await settle();
  reply = () => json({ net: 9 });
  expect(await api("GET", BAL)).toEqual({ net: 9 });
});

test("never loaded: it says that it needs internet", async () => {
  reply = cut;
  await expect(api("GET", BAL)).rejects.toMatchObject({ status: 0, detail: "Not loaded on this device yet. It needs internet." });
});

test("a saved answer older than 30 days is not shown", async () => {
  await store.saveRead({ path: BAL, body: { net: 5 }, at: Date.now() - MAX_READ_AGE_MS - 1000 }, 0);
  store.reads.set(BAL, { path: BAL, body: { net: 5 }, at: Date.now() - MAX_READ_AGE_MS - 1000 });
  reply = cut;
  await expect(api("GET", BAL)).rejects.toMatchObject({ status: 0 });
});

test("one bar of signal: after ten seconds the saved answer, without one it keeps waiting", async () => {
  reply = () => json({ net: 5 });
  await api("GET", BAL);
  await settle();
  vi.useFakeTimers();
  reply = (p) => (p === "/health" ? json({ ok: true }) : new Promise<Response>(() => undefined));
  const kept = api("GET", BAL);
  let other = "waiting";
  void api("GET", "/groups/2/balances/").then(
    () => (other = "answered"),
    () => (other = "failed"),
  );
  await vi.advanceTimersByTimeAsync(PATIENCE_MS + 50);
  expect(await kept).toEqual({ net: 5 });
  expect(other).toBe("waiting");
  expect(isOnline()).toBe(true); // slow is not offline: asked separately
});

test("200 answers at most, the oldest go first, and none older than 30 days", () => {
  const now = 10 * MAX_READ_AGE_MS;
  const rows = Array.from({ length: MAX_READS + 2 }, (_, i) => ({ path: `p${i}`, at: now - i }));
  expect(surplus(rows, now).sort()).toEqual([`p${MAX_READS}`, `p${MAX_READS + 1}`].sort());
  expect(surplus([{ path: "old", at: now - MAX_READ_AGE_MS - 1 }, { path: "new", at: now }], now)).toEqual(["old"]);
});

test("an answer that arrives after the clean-up is not written", async () => {
  let answer!: (r: Response) => void;
  reply = () => new Promise<Response>((r) => (answer = r));
  const late = api("GET", BAL);
  await settle();
  await clearDevice();
  answer(json({ net: 5 }));
  expect(await late).toEqual({ net: 5 });
  await settle();
  expect(store.reads.size).toBe(0);
  reply = () => json({ net: 6 });
  await api("GET", BAL); // the companion: asked after it, it is
  await settle();
  expect(store.reads.size).toBe(1);
});

test("another person, or nobody, ends what was kept; the same person keeps it", async () => {
  reply = (p) => json(p === "/me" ? ME : { net: 5 });
  await api("GET", "/me");
  await api("GET", BAL);
  await settle();
  await api("GET", "/me");
  expect(store.reads.has(BAL)).toBe(true);
  reply = () => json({ ...ME, profile: { id: 2 } });
  await api("GET", "/me");
  expect(store.reads.has(BAL)).toBe(false);
  reply = (p) => json(p === "/me" ? ME : { net: 5 });
  await api("GET", BAL);
  await settle();
  reply = () => json({ authenticated: false, profile: null, guest_memberships: [] });
  await api("GET", "/me");
  expect(store.reads.has(BAL)).toBe(false);
});

test("signing in names the person too, before any other answer is kept", async () => {
  document.cookie = "csrftoken=tok";
  reply = () => json(ME);
  await api("POST", "/auth/login", {});
  expect(await store.owner()).toBe("profile 1");
});

test("'As of' shows the time of the oldest figure, only without a connection", async () => {
  reply = () => json({ net: 5 });
  vi.useFakeTimers({ toFake: ["Date"], now: 1_000_000 });
  await api("GET", BAL);
  const asOf = () => renderHook(() => useAsOf([BAL])).result.current;
  expect(asOf()).toBeNull();
  noAnswer();
  expect(asOf()).toBe(1_000_000);
  serverAnswered();
  expect(asOf()).toBeNull();
});

test("our own 502 and 503 are answers, a proxy's are not", () => {
  expect(isNoConnection(503, "google_disabled")).toBe(false);
  expect(isNoConnection(502, "email_send_failed")).toBe(false);
  expect(isNoConnection(503, "network")).toBe(true);
  expect(isNoConnection(530, "network")).toBe(true);
  expect(isNoConnection(500, "network")).toBe(false);
  expect(isNoConnection(0, "network")).toBe(true);
});
