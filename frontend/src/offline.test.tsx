// Ticket 073: what the pages show and do without a connection. The sending itself: lib/outbox.test.ts.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import { RequireAccess } from "./auth";
import { ConnectionWatch, LastKnown, OfflineBar, OnlineOnly } from "./components/Offline";
import { OthersRows, stateText, useAskBeforeSignOut, WaitingSummary } from "./components/Waiting";
import AddExpensePanel from "./desktop/AddExpensePanel";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, row, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { noAnswer, serverAnswered } from "./lib/connection";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import type { FormValues } from "./lib/expenseBody";
import { clearDevice, load, snapshot, type Waiting } from "./lib/outbox";
import { signOut } from "./lib/push";
import Balances from "./pages/Balances";
import Expenses from "./pages/Expenses";

const ME = { authenticated: true, guest_memberships: [], profile: { id: 1, main_group_id: 1, display_name: "Ann" } };
const NOBODY = { authenticated: false, guest_memberships: [], profile: null };
let store: MemoryStore;

const VALUES = { amountText: "12.50", currency: "EUR", manualRate: "", description: "Mercato", category: 12, date: "2026-12-27", payerId: 1, who: "half", percent: 50, mode: "none", exactTexts: {}, sharesTexts: {}, subset: [1, 2] } as unknown as FormValues;
const waits = (over: Partial<Waiting> = {}): Waiting => ({ v: 1, id: "a", groupId: 1, groupName: "Home", currency: "EUR", memberId: 1, memberIds: [1, 2], solo: false, owner: 1, values: VALUES, body: { preset: "half" }, files: [], createdAt: 1, state: "waiting", tries: 0, maybe: false, replaces: [], ...over });
const put = async (...rows: Waiting[]) => {
  for (const r of rows) await store.putWaiting(r);
  await act(() => load());
};

const TWO = makeGroup();
function api(extra: ApiRoutes = {}, group: GroupDetail = TWO): ApiRoutes {
  return {
    "GET /me": () => ({ json: ME }),
    "GET /health": () => ({ json: { ok: true } }),
    "GET /groups/": () => ({ json: [{ id: 1, name: "Home", currency: "EUR", is_main: true }, { id: 2, name: "Rome trip", currency: "EUR", is_main: false }] }),
    "GET /groups/1/": () => ({ json: group }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/category-defaults/": () => ({ json: {} }),
    "GET /groups/1/descriptions/": () => ({ json: [] }),
    "GET /groups/1/bank-rows/": () => ({ json: { rows: [], counts: {}, category_splits: {} } }),
    "GET /groups/1/balances/": () => ({ json: { currency: "EUR", members: [{ member_id: 1, net: 500, paid: 1000, owed: 500 }], transfers: [{ from_member: 2, to_member: 1, amount_cents: 500, can_move_to_home: false, to_profile: null }] } }),
    "GET /groups/1/settlements/": () => ({ json: [] }),
    "GET /groups/1/expenses/": () => ({ json: { count: 1, page: 1, month_totals: {}, results: [row()] } }),
    "GET /groups/1/rate/": () => ({ json: { currency: "GBP", date: "x", rate: "1.10" } }),
    "POST /groups/1/expenses/": () => ({ status: 201, json: row({ id: 77, description: "Mercato" }) }),
    ...extra,
  };
}
/** Same routes, but nothing gets through until `on()`. */
function line(routes: ApiRoutes): { calls: Call[]; cut: () => void; on: () => void } {
  const calls = mockApi(routes);
  const real = globalThis.fetch;
  let up = true;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (!up) throw new TypeError("failed to fetch");
    return real(url, init);
  });
  return { calls, cut: () => { up = false; act(() => noAnswer()); }, on: () => { up = true; act(() => serverAnswered()); } };
}
const page = (path: string, el: React.ReactNode) => (
  <>
    <OfflineBar />
    <Routes>
      <Route path="/g/1" element={<Outlet context={TWO} />}>
        <Route path={path} element={el} />
      </Route>
    </Routes>
  </>
);

beforeEach(() => {
  store = new MemoryStore();
  setStoreForTests(store);
  serverAnswered();
});
afterEach(async () => {
  resetWidth();
  await act(() => clearDevice());
  setStoreForTests(null);
  act(() => serverAnswered());
  vi.unstubAllGlobals();
  localStorage.clear();
});

const type = (q: Pick<typeof screen, "getByLabelText">, text: string) => fireEvent.change(q.getByLabelText("In one line"), { target: { value: text } });
async function phone() {
  const l = line(api());
  renderWith(page("expenses", <Expenses />), "/g/1/expenses");
  await screen.findByText("Rent");
  await waitFor(() => expect(screen.getByLabelText("Add expense")).toBeEnabled());
  return l;
}
async function openAdd() {
  fireEvent.click(screen.getByLabelText("Add expense"));
  return within(await screen.findByRole("dialog", { name: "New expense" }));
}

test("offline a foreign expense can be saved without a rate, and the form says when it is converted", async () => {
  const { cut } = await phone();
  cut();
  const form = await openAdd();
  type(form, "20 gbp taxi");
  expect(form.getByTestId("converted")).toHaveTextContent(/^Converted when it is sent, at the rate of \d+ [A-Z][a-z]{2}\.$/);
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  const r = await screen.findByTestId("waiting-row");
  expect(r).toHaveTextContent("taxi");
  expect(r).toHaveTextContent("20.00 GBP");
  expect(r).toHaveTextContent("Waiting to send");
  expect(screen.getByTestId("waiting-hint")).toHaveTextContent("Open Sharelo when you are online to send them.");
  expect(snapshot().rows[0].body).toMatchObject({ original_currency: "GBP", original_amount_cents: 2000 });
  expect(snapshot().rows[0].body).not.toHaveProperty("rate_used");
});

test("online Save stays off while the rate is not known", async () => {
  mockApi(api());
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => (url.includes("/rate/") ? new Promise(() => undefined) : real(url, init)));
  renderWith(page("expenses", <Expenses />), "/g/1/expenses");
  await waitFor(() => expect(screen.getByLabelText("Add expense")).toBeEnabled());
  const form = await openAdd();
  type(form, "20 gbp taxi");
  expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
});

test("offline 'Save and add another' empties the form and says that the expense waits", async () => {
  const { cut } = await phone();
  cut();
  const form = await openAdd();
  type(form, "12.50 mercato");
  fireEvent.click(form.getByRole("button", { name: "Save and add another" }));
  expect(await form.findByText("mercato waits on this device")).toBeInTheDocument();
  expect(form.queryByRole("button", { name: "Undo" })).toBeNull();
  await waitFor(() => expect(form.getByLabelText("In one line")).toHaveValue(""));
  expect(snapshot().rows).toHaveLength(1);
});

test("the desktop panel closes offline too, with the same body as the phone", async () => {
  const { cut } = await phone();
  cut();
  type(await openAdd(), "12.50 mercato");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByTestId("waiting-row");
  const phoneBody = snapshot().rows[0].body;
  store.rows.clear();
  await act(() => load());
  // The group's frame, which is not part of this page, reads it when the group opens.
  await store.saveRead({ path: "/groups/1/", body: TWO, at: Date.now() }, await store.epoch());
  const onWaits = vi.fn();
  setWidth(1440);
  renderWith(<AddExpensePanel groupId={1} onClose={() => undefined} onSaved={() => undefined} onWaits={onWaits} />);
  await screen.findByRole("dialog", { name: "Add expense" });
  await waitFor(() => expect(screen.getAllByLabelText("In one line")).toHaveLength(1));
  type(screen, "12.50 mercato");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(onWaits).toHaveBeenCalledWith("mercato", false));
  expect(snapshot().rows[0].body).toEqual(phoneBody);
});

// ---- 087: "saved" means stored ----

/** The device takes no write until `now()`; it gives up when it is told to, like the real one. */
function gate() {
  const real = store.putWaiting;
  let open!: () => void;
  const opened = new Promise<void>((r) => (open = r));
  store.putWaiting = async (row, signal?: AbortSignal) => {
    await Promise.race([opened, new Promise((_, no) => signal?.addEventListener("abort", () => no(signal.reason as Error)))]);
    return real(row);
  };
  return {
    now: () => act(async () => open()),
    normal: () => void (store.putWaiting = real),
  };
}
const refuseWith = (error: Error) => {
  const real = store.putWaiting;
  store.putWaiting = async () => Promise.reject(error);
  return { normal: () => void (store.putWaiting = real) };
};
const newExpense = () => screen.queryByRole("dialog", { name: "New expense" });

describe("test_storing_fails_and_the_form_keeps_everything", () => {
  const full = "This device is full, so the expense is not saved. Free some space, or save when you are online.";
  const cannot = "There is no connection, and this browser cannot keep expenses offline.";
  test.each([
    ["full", () => refuseWith(new DOMException("full", "QuotaExceededError")), full],
    ["refused", () => refuseWith(new DOMException("no", "UnknownError")), cannot],
    ["no answer", gate, cannot],
  ])("%s", async (kind, breakIt, message) => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"], shouldAdvanceTime: true });
    onTestFinished(() => void vi.useRealTimers());
    const { cut } = await phone();
    cut();
    const form = await openAdd();
    type(form, "12.50 mercato");
    fireEvent.change(form.getByLabelText("Description"), { target: { value: "mercato rionale" } });
    fireEvent.change(form.getByLabelText("Date"), { target: { value: "2026-12-24" } });
    fireEvent.click(form.getByRole("button", { name: /›|Choose…/, expanded: false }));
    fireEvent.click(form.getByRole("tab", { name: "Food and drink" }));
    fireEvent.click(form.getByRole("option", { name: "Dining out" }));
    fireEvent.click(form.getByRole("button", { name: "Only me" }));
    const device = breakIt();
    fireEvent.click(form.getByRole("button", { name: "Save" }));
    if (kind === "no answer") await act(() => vi.advanceTimersByTimeAsync(5_000));

    expect(await form.findByText(message)).toBeInTheDocument();
    expect(newExpense()).toBeInTheDocument();
    expect(form.getByLabelText(/^Amount/)).toHaveValue("12.50");
    expect(form.getByLabelText("Description")).toHaveValue("mercato rionale");
    expect(form.getByLabelText("Date")).toHaveValue("2026-12-24");
    expect(form.getByRole("button", { name: "Food and drink › Dining out" })).toBeInTheDocument();
    expect(form.getByRole("button", { name: "Only me" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByTestId("waiting-row")).toBeNull();

    device.normal();
    fireEvent.click(form.getByRole("button", { name: "Save" }));
    expect(await screen.findAllByTestId("waiting-row")).toHaveLength(1);
    expect(newExpense()).toBeNull();
    expect(store.rows.size).toBe(1);
    expect([...store.rows.values()][0].body).toMatchObject({ amount_cents: 1250, description: "mercato rionale", date: "2026-12-24", category: 11, preset: "personal" });
  });

  test("a device that stores: the form closes and one row waits", async () => {
    const { cut } = await phone();
    cut();
    type(await openAdd(), "12.50 mercato");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findAllByTestId("waiting-row")).toHaveLength(1);
    expect(newExpense()).toBeNull();
  });
});

test.each(["offline", "online"])("%s: the form is there until the expense is stored, and a second tap stores nothing more", async (where) => {
  const { cut, calls } = await phone();
  if (where === "offline") cut();
  const device = gate();
  type(await openAdd(), "12.50 mercato");
  const save = screen.getByRole("button", { name: "Save" });
  fireEvent.click(save);
  fireEvent.click(save);
  await act(async () => void (await new Promise((r) => setTimeout(r, 30))));
  expect(newExpense()).toBeInTheDocument();
  expect(save).toBeDisabled();
  expect(screen.queryByText("saving…")).toBeNull();
  expect(calls.filter((c) => c.method === "POST")).toEqual([]);
  await device.now();
  await waitFor(() => expect(newExpense()).toBeNull());
  if (where === "offline") expect(await screen.findAllByTestId("waiting-row")).toHaveLength(1);
  else await waitFor(() => expect(calls.filter((c) => c.method === "POST")).toHaveLength(1));
});

test("a device that needs four seconds is slow, not broken: one row", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"], shouldAdvanceTime: true });
  onTestFinished(() => void vi.useRealTimers());
  const { cut } = await phone();
  cut();
  const device = gate();
  type(await openAdd(), "12.50 mercato");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await act(() => vi.advanceTimersByTimeAsync(4_000));
  expect(newExpense()).toBeInTheDocument();
  await device.now();
  expect(await screen.findAllByTestId("waiting-row")).toHaveLength(1);
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(newExpense()).toBeNull();
  expect(store.rows.size).toBe(1);
});

/** Online: the server refuses, but only once `now()` is called. */
async function refusedLater(el: React.ReactNode, path: string) {
  let answer!: () => void;
  const until = new Promise<void>((r) => (answer = r));
  mockApi(api({ "POST /groups/1/expenses/": () => ({ status: 400, json: { code: "no_rate", detail: "No rate for that day" } }) }));
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (init?.method === "POST") await until;
    return real(url, init);
  });
  const view = renderWith(el, path);
  await waitFor(() => expect(store.reads.has("/groups/1/category-defaults/")).toBe(true));
  return { view, now: () => act(async () => answer()) };
}

test("refused with the page still open: the form is back with the text, and no row stays", async () => {
  const { now } = await refusedLater(page("expenses", <Expenses />), "/g/1/expenses");
  await waitFor(() => expect(screen.getByLabelText("Add expense")).toBeEnabled());
  type(await openAdd(), "12.50 mercato");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await screen.findByText("saving…");
  await now();
  const form = within(await screen.findByRole("dialog", { name: "New expense" }));
  expect(form.getByText("No rate for that day")).toBeInTheDocument();
  expect(form.getByLabelText("Description")).toHaveValue("mercato");
  expect(store.rows.size).toBe(0);
});

test.each(["phone page", "desktop panel"])("refused after the %s was left: the expense is in the list with its reason", async (where) => {
  const desktop = where === "desktop panel";
  if (desktop) setWidth(1440);
  const { view, now } = await refusedLater(
    desktop ? <AddExpensePanel groupId={1} onClose={() => undefined} onSaved={() => undefined} onWaits={() => undefined} /> : page("expenses", <Expenses />),
    desktop ? "/" : "/g/1/expenses",
  );
  if (desktop) await screen.findByRole("dialog", { name: "Add expense" });
  else {
    await waitFor(() => expect(screen.getByLabelText("Add expense")).toBeEnabled());
    await openAdd();
  }
  type(screen, "12.50 mercato");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect([...store.rows.values()][0]?.maybe).toBe(true)); // the request is on its way
  view.unmount();
  await now();
  await waitFor(() => expect(snapshot().rows).toMatchObject([{ state: "refused", body: { description: "mercato" }, reason: { text: "No rate for that day" } }]));
  await waitFor(() => expect(snapshot().saving.size).toBe(0));
});

test.each([true, false])("Delete of a waiting expense when the device refuses (%s): said in the form, and nothing is gone", async (refuses) => {
  await phone();
  await put(waits());
  fireEvent.click(within(await screen.findByTestId("waiting-row")).getByRole("button"));
  if (refuses) store.changeWaiting = async () => Promise.reject(new DOMException("no", "UnknownError"));
  fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
  fireEvent.click(screen.getByRole("button", { name: "Delete for good" }));
  if (refuses) {
    expect(await screen.findByText("This device did not accept the change. Try again.")).toBeInTheDocument();
    expect(store.rows.size).toBe(1);
  } else {
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Waiting expense" })).toBeNull());
    expect(store.rows.size).toBe(0);
  }
});

test("a waiting expense that another tab sends while it is open here: the form stays, and Save says where it is", async () => {
  await phone();
  await put(waits());
  fireEvent.click(within(await screen.findByTestId("waiting-row")).getByRole("button"));
  fireEvent.change(await screen.findByLabelText("Description"), { target: { value: "Mercato and more" } });
  store.rows.clear();
  await act(() => load());
  expect(screen.queryByTestId("waiting-row")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("This expense was sent meanwhile. You find it in the list.")).toBeInTheDocument();
  expect(screen.getByLabelText("Description")).toHaveValue("Mercato and more");
});

test("a stored expense opens offline, but Save and Delete are off and say why", async () => {
  const { cut, on } = await phone();
  cut();
  fireEvent.click(screen.getByText("Rent"));
  const form = within(await screen.findByRole("dialog", { name: "Edit expense" }));
  expect(form.getByText("This needs internet.")).toBeInTheDocument();
  expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
  expect(form.getByRole("button", { name: "Delete" })).toBeDisabled();
  on();
  expect(form.queryByText("This needs internet.")).toBeNull();
  expect(form.getByRole("button", { name: "Save" })).toBeEnabled();
});

test("settling needs internet; Balances says how old it is and what is not counted", async () => {
  const { cut, on } = line(api());
  await put(waits(), waits({ id: "b", groupId: 2 }));
  renderWith(page("balances", <Balances />), "/g/1/balances");
  await screen.findByText(/Bea pays Ann/);
  expect(screen.queryByTestId("as-of")).toBeNull();
  expect(screen.getByTestId("not-counted")).toHaveTextContent("1 waiting expense is not counted here.");
  cut();
  expect(screen.getByTestId("as-of")).toHaveTextContent(/^As of \d+ [A-Z][a-z]{2}, \d\d:\d\d$/);
  fireEvent.click(screen.getByRole("button", { name: "Settle" }));
  const sheet = within(screen.getByRole("dialog", { name: "Settle up" }));
  expect(sheet.getByText("This needs internet.")).toBeInTheDocument();
  expect(sheet.getByRole("button", { name: "Settle" })).toBeDisabled();
  on();
  expect(sheet.getByRole("button", { name: "Settle" })).toBeEnabled();
  expect(screen.queryByTestId("as-of")).toBeNull();
});

test("for Home the waiting expenses of all groups count", async () => {
  mockApi(api());
  await put(waits(), waits({ id: "b", groupId: 2 }), waits({ id: "c", state: "deleting" }));
  renderWith(<LastKnown reads={[]} groupId={null} />);
  expect(await screen.findByText("2 waiting expenses are not counted here.")).toBeInTheDocument();
});

test("a part that needs the server is off offline, and what was typed stays", () => {
  mockApi(api());
  renderWith(
    <OnlineOnly what="Importing">
      <input aria-label="Name" />
      <button type="button">Upload</button>
    </OnlineOnly>,
  );
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "x" } });
  expect(screen.getByRole("button", { name: "Upload" })).toBeEnabled();
  act(() => noAnswer());
  expect(screen.getByRole("button", { name: "Upload" })).toBeDisabled();
  expect(screen.getByText("Importing needs internet.")).toBeInTheDocument();
  act(() => serverAnswered());
  expect(screen.getByLabelText("Name")).toHaveValue("x");
  expect(screen.getByRole("button", { name: "Upload" })).toBeEnabled();
});

// ---- who is signed in ----

const guarded = (
  <Routes>
    <Route element={<RequireAccess />}>
      <Route path="/groups" element={<p>inside</p>} />
    </Route>
    <Route path="/login" element={<p>sign in</p>} />
  </Routes>
);

test("no answer about who is signed in: the saved one counts", async () => {
  await store.saveRead({ path: "/me", body: ME, at: Date.now() }, 0);
  line(api()).cut();
  renderWith(guarded, "/groups");
  expect(await screen.findByText("inside")).toBeInTheDocument();
});

test("no answer and nothing saved: it says that it needs internet, not 'sign in'", async () => {
  line(api()).cut();
  renderWith(guarded, "/groups");
  expect(await screen.findByText("Not loaded on this device yet. It needs internet.")).toBeInTheDocument();
  expect(screen.queryByText("sign in")).toBeNull();
});

test("the server says that nobody is signed in: sign in", async () => {
  mockApi(api({ "GET /me": () => ({ json: NOBODY }) }));
  renderWith(guarded, "/groups");
  expect(await screen.findByText("sign in")).toBeInTheDocument();
});

// ---- words of a row ----

test("a server error, a refusal and no connection read differently", () => {
  const at = new Date(2026, 11, 27, 14, 5).getTime();
  expect(stateText(waits(), false)).toBe("Waiting to send");
  expect(stateText(waits(), true)).toBe("Sending…");
  expect(stateText(waits({ state: "error", tries: 5, lastTry: at }), false)).toBe("Not sent yet: the server answered with an error. Tried 5 times, last at 14:05.");
  expect(stateText(waits({ state: "error", tries: 1, lastTry: at }), false)).toContain("Tried once,");
  expect(stateText(waits({ state: "refused", reason: { code: "x", text: "Cid joined Home. Check the split." } }), false)).toBe("Not sent: Cid joined Home. Check the split.");
  expect(stateText(waits({ state: "deleting" }), false)).toBe("Deleting…");
  expect(stateText(waits({ state: "deleting", tries: 2, lastTry: at }), false)).toContain("Not done yet: the server answered with an error");
});

test("a row with a server error does not ask to be online", async () => {
  mockApi(api());
  await put(waits({ state: "error", tries: 2, lastTry: Date.now() }));
  renderWith(<WaitingSummary />);
  fireEvent.click(await screen.findByTestId("waiting-summary"));
  expect(await screen.findByTestId("waiting-row")).toHaveTextContent("the server answered with an error");
  expect(screen.queryByTestId("waiting-hint")).toBeNull();
});

test("the groups page counts waiting and refused rows of all groups", async () => {
  mockApi(api());
  await put(waits(), waits({ id: "b", groupId: 2, groupName: "Rome trip" }), waits({ id: "c", groupId: 9, groupName: "Old flat", state: "refused", reason: { code: "no_access", text: "You no longer have access to Old flat." } }));
  renderWith(<WaitingSummary />);
  const summary = await screen.findByTestId("waiting-summary");
  expect(summary).toHaveTextContent("2 expenses waiting, 1 not sent");
  fireEvent.click(summary);
  expect((await screen.findAllByTestId("waiting-row")).map((r) => /Home|Rome trip|Old flat/.exec(r.textContent!)![0])).toEqual(["Home", "Rome trip", "Old flat"]);
});

// ---- other people's rows ----

test("rows of an ended session: a number and no content, for the sign-in page and for another account", async () => {
  await put(waits(), waits({ id: "b" }));
  mockApi(api({ "GET /me": () => ({ json: NOBODY }) }));
  const first = renderWith(<OthersRows />);
  const card = await screen.findByTestId("others-rows");
  expect(card).toHaveTextContent("2 expenses wait on this device. Sign in again to send them.");
  expect(card).not.toHaveTextContent("Mercato");
  first.unmount();
  mockApi(api({ "GET /me": () => ({ json: { ...ME, profile: { ...ME.profile, id: 9 } } }) }));
  renderWith(<OthersRows />);
  const other = await screen.findByTestId("others-rows");
  expect(other).toHaveTextContent("Sign in with the account that wrote them to send them.");
  expect(other).not.toHaveTextContent("Mercato");
  fireEvent.click(within(other).getByRole("button", { name: "Delete them" }));
  expect(snapshot().rows).toHaveLength(2); // it asks first
  fireEvent.click(within(other).getByRole("button", { name: "Delete for good" }));
  await waitFor(() => expect(store.rows.size).toBe(0));
});

test("a guest cannot sign in again, so their rows are written out", async () => {
  await put(waits({ owner: null }));
  mockApi(api({ "GET /me": () => ({ json: NOBODY }) }));
  renderWith(<OthersRows />);
  expect(await screen.findByTestId("others-rows")).toHaveTextContent("27 Dec · Mercato · 12.50 EUR (Home)");
});

test("my own rows are not listed as somebody else's", async () => {
  await put(waits());
  mockApi(api());
  renderWith(<OthersRows />);
  await act(async () => void (await new Promise((r) => setTimeout(r, 20))));
  expect(screen.queryByTestId("others-rows")).toBeNull();
});

// ---- signing out ----

function Leave({ out }: { out: () => void }) {
  const { ask, question } = useAskBeforeSignOut(out);
  return (
    <>
      <button type="button" onClick={ask}>
        Leave
      </button>
      {question}
    </>
  );
}

test("signing out asks only when something waits", async () => {
  mockApi(api());
  const out = vi.fn();
  renderWith(<Leave out={out} />);
  fireEvent.click(screen.getByText("Leave"));
  expect(out).toHaveBeenCalledTimes(1);
  await put(waits(), waits({ id: "b" }), waits({ id: "c" }));
  fireEvent.click(screen.getByText("Leave"));
  expect(out).toHaveBeenCalledTimes(1);
  const ask = within(screen.getByRole("dialog", { name: "Sign out" }));
  expect(ask.getByText("3 expenses are not sent yet. Signing out deletes them.")).toBeInTheDocument();
  fireEvent.click(ask.getByRole("button", { name: "Sign out and delete them" }));
  expect(out).toHaveBeenCalledTimes(2);
});

test("'Send now' sends, and then nothing is lost by signing out", async () => {
  document.cookie = "csrftoken=tok";
  mockApi(api());
  renderWith(<Leave out={() => undefined} />);
  await put(waits());
  fireEvent.click(screen.getByText("Leave"));
  fireEvent.click(screen.getByRole("button", { name: "Send now" }));
  expect(await screen.findByText("Everything here is sent.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeEnabled();
});

test("offline signing out is off and says why", async () => {
  mockApi(api());
  const out = vi.fn();
  renderWith(<Leave out={out} />);
  act(() => noAnswer());
  fireEvent.click(screen.getByText("Leave"));
  expect(screen.getByText("Signing out and sending need internet.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeDisabled();
  expect(out).not.toHaveBeenCalled();
});

test("signing out empties the device; a refused one deletes nothing", async () => {
  document.cookie = "csrftoken=tok";
  await put(waits());
  await store.saveRead({ path: "/me", body: ME, at: 1 }, 0);
  let status = 500;
  mockApi({ "POST /auth/logout": () => ({ status, json: { code: "server_error", detail: "boom" } }) });
  await expect(signOut()).rejects.toThrow();
  expect([store.rows.size, store.reads.size]).toEqual([1, 1]);
  status = 204;
  await act(() => signOut());
  expect([store.rows.size, store.reads.size]).toEqual([0, 0]);
});

// ---- back online ----

test("the connection returns: waiting rows are sent, pages read again, one notice", async () => {
  const l = line(api());
  await put(waits(), waits({ id: "b" }));
  l.cut();
  renderWith(<ConnectionWatch />);
  l.on();
  expect(await screen.findByText("2 expenses sent")).toBeInTheDocument();
  expect(l.calls.filter((c) => c.method === "POST")).toHaveLength(2);
});

test("one lost request: the server is asked again within seconds, but not twice in a minute", async () => {
  vi.useFakeTimers();
  try {
    const l = line(api());
    renderWith(<ConnectionWatch />);
    await act(() => vi.advanceTimersByTimeAsync(10));
    const asked = () => l.calls.filter((c) => c.path === "/health").length;
    act(() => noAnswer());
    await act(() => vi.advanceTimersByTimeAsync(2_100));
    expect(asked()).toBe(1);
    act(() => noAnswer());
    await act(() => vi.advanceTimersByTimeAsync(5_000));
    expect(asked()).toBe(1);
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect(asked()).toBe(2);
  } finally {
    vi.useRealTimers();
  }
});
