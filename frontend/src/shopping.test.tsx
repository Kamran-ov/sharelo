// Ticket 093: the shopping page and the switch, on both layouts. The queue itself: lib/shoppingQueue.test.ts.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import { ConnectionWatch } from "./components/Offline";
import { PantryCard } from "./components/PantrySwitch";
import ShoppingPage from "./components/ShoppingList";
import { OthersRows, useAskBeforeSignOut, WaitingSummary } from "./components/Waiting";
import AddExpensePanel from "./desktop/AddExpensePanel";
import { groupSections } from "./desktop/Sidebar";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, row, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { noAnswer, serverAnswered } from "./lib/connection";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import { clearDevice } from "./lib/outbox";
import { applyChanges, type Change, type ShoppingItem } from "./lib/shopping";
import { clearShopping, loadShopping, shoppingSnapshot, type WaitingChange } from "./lib/shoppingQueue";
import { useAddRequest } from "./pages/AddShortcut";
import { groupTabs } from "./pages/GroupShell";
import Groups from "./pages/Groups";
import { shoppingKey } from "./pages/useShopping";

const ME = { authenticated: true, guest_memberships: [], profile: { id: 1, main_group_id: 1, display_name: "Ann" } };
const GROUP = makeGroup({ pantry_on: true });
const item = (uid: string, name: string, over: Partial<ShoppingItem> = {}): ShoppingItem => ({ uid, name, amount_milli: null, unit: "", note: "", ticked: false, section: "other", ...over });
const MILK = item("m", "Milk", { amount_milli: 2_000_000, unit: "ml", section: "dairy" });
const BREAD = item("b", "Bread", { section: "bakery" });

let store: MemoryStore;
let items: ShoppingItem[];
let revision: number;
let result: (c: Change) => { result: string; code: string | null };
let calls: Call[];

function api(extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: ME }),
    "GET /health": () => ({ json: { ok: true } }),
    "GET /groups/": () => ({ json: [] }),
    "GET /groups/1/": () => ({ json: GROUP }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/shopping/": () => ({ json: { revision, items } }),
    "GET /groups/1/pantry/": () => ({ json: { revision, items: [], products: [], typical: [] } }),
    "GET /groups/1/shopping/suggestions/": () => ({ json: [{ name: "Oat milk", section: "dairy" }, { name: "Milk", section: "dairy" }] }),
    "POST /groups/1/shopping/changes/": ({ body }) => {
      const results = (body!.changes as (Change & { id: string })[]).map((c) => {
        const r = result(c);
        if (r.result === "done") items = applyChanges(items, [{ change: c }], (key) => (key === "oat milk" ? "dairy" : "other"));
        revision++;
        return { id: c.id, ...r };
      });
      return { json: { results, list: { revision, items } } };
    },
    ...extra,
  };
}

/** Where "Finish and add the expense" leads. */
let asked: (number | undefined)[];
function ExpensesStub() {
  useAddRequest((category) => void asked.push(category));
  return <p>the expenses page</p>;
}
const page = (group: GroupDetail = GROUP) => (
  <Routes>
    <Route path="/g/1" element={<Outlet context={group} />}>
      <Route path="shopping" element={<ShoppingPage />} />
      <Route path="expenses" element={<ExpensesStub />} />
    </Route>
  </Routes>
);
async function open(extra: ApiRoutes = {}) {
  calls = mockApi(api(extra));
  const got = renderWith(page(), "/g/1/shopping");
  await screen.findByTestId("shopping-open");
  return got;
}
const type = (text: string) => fireEvent.change(screen.getByLabelText("Add a product"), { target: { value: text } });
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const line = (name: string | RegExp) => screen.findByRole("checkbox", { name });
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const sent = () => calls.filter((c) => c.method === "POST").flatMap((c) => c.body!.changes as Change[]);

beforeEach(() => {
  store = new MemoryStore();
  setStoreForTests(store);
  serverAnswered();
  items = [MILK, BREAD];
  revision = 5;
  result = () => ({ result: "done", code: null });
  asked = [];
});
afterEach(async () => {
  resetWidth();
  await act(async () => {
    clearShopping();
    await clearDevice();
  });
  setStoreForTests(null);
  serverAnswered();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe.each([["phone", 390], ["desktop", 1280]])("%s", (_, width) => {
  beforeEach(() => setWidth(width));

  test("lines stand in their sections, in the order of a shop", async () => {
    await open();
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Bakery", "Dairy & eggs"]);
    expect(await line("Milk, 2 l")).not.toBeChecked();
  });

  test("a typed line fills the fields, and what is changed there by hand wins", async () => {
    await open();
    type("flour 500 g");
    expect([field("Product").value, field("Amount").value, field("Unit").value]).toEqual(["flour", "500", "g"]);
    fireEvent.change(field("Amount"), { target: { value: "2" } });
    fireEvent.change(field("Unit"), { target: { value: "kg" } });
    fireEvent.change(field("Note"), { target: { value: "type 00" } });
    type("flour 500 g "); // typed on
    expect(field("Amount").value).toBe("2");
    fireEvent.click(button("Add"));
    expect(await line("flour, 2 kg")).toBeInTheDocument();
    expect(screen.getByText("type 00")).toBeInTheDocument();
    expect(field("Add a product").value).toBe("");
    expect(screen.queryByTestId("shopping-read")).not.toBeInTheDocument();
  });

  test("a product that is on the list goes up instead, and Undo takes it back", async () => {
    await open();
    type("MILK 1 l");
    fireEvent.click(button("Add"));
    expect(await line("Milk, 3 l")).toBeInTheDocument();
    expect(screen.getByText("Milk is now 3 l")).toBeInTheDocument();
    fireEvent.click(button("Undo"));
    expect(await line("Milk, 2 l")).toBeInTheDocument();
    await waitFor(() => expect(items).toHaveLength(2));
  });

  test("an amount that cannot be read keeps Add off and says why", async () => {
    await open();
    type("flour");
    fireEvent.change(field("Amount"), { target: { value: "much" } });
    expect(button("Add")).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("Enter an amount");
    fireEvent.change(field("Amount"), { target: { value: "" } });
    expect(button("Add")).toBeEnabled();
  });

  test("a product bought before is one tap, with the amount that was typed", async () => {
    await open();
    type("mil 1 l");
    const before = screen.getByRole("group", { name: "Bought before" });
    expect(within(before).getByRole("button", { name: /^Milk/ })).toHaveTextContent("on the list");
    fireEvent.click(within(before).getByRole("button", { name: "Oat milk" }));
    expect(await line("Oat milk, 1 l")).toBeInTheDocument();
  });

  test("a tap puts a line in the basket, and Undo or another tap takes it out", async () => {
    await open();
    fireEvent.click(await line("Milk, 2 l"));
    const basket = await screen.findByTestId("shopping-done");
    expect(within(basket).getByRole("checkbox", { name: "Milk, 2 l" })).toBeChecked();
    fireEvent.click(button("Undo"));
    await waitFor(() => expect(screen.queryByTestId("shopping-done")).not.toBeInTheDocument());
    fireEvent.click(await line("Milk, 2 l"));
    fireEvent.click(within(await screen.findByTestId("shopping-done")).getByRole("checkbox"));
    await waitFor(() => expect(screen.queryByTestId("shopping-done")).not.toBeInTheDocument());
    expect(sent().map((c) => c.type)).toEqual(["tick", "untick", "tick", "untick"]);
  });

  test("a line is changed in its form, and its section is remembered apart", async () => {
    await open();
    fireEvent.click(button("Change Milk"));
    const form = await screen.findByRole("dialog", { name: "Change Milk" });
    expect((within(form).getByLabelText("Amount") as HTMLInputElement).value).toBe("2");
    fireEvent.change(within(form).getByLabelText("Amount"), { target: { value: "3" } });
    fireEvent.change(within(form).getByLabelText(/^Section/), { target: { value: "frozen" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    expect(await line("Milk, 3 l")).toBeInTheDocument();
    expect(sent()).toMatchObject([{ type: "edit", items: ["m"], amount_milli: 3_000_000 }, { type: "section", name: "Milk", section: "frozen" }]);
    expect(screen.getByRole("heading", { name: "Frozen" })).toBeInTheDocument();
  });

  test("saving a form in which nothing was changed sends nothing", async () => {
    await open();
    fireEvent.click(button("Change Milk"));
    fireEvent.click(await screen.findByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument());
    expect(sent()).toEqual([]);
  });

  test("a removed line comes back with Undo, also when the server's list has lost it", async () => {
    await open();
    fireEvent.click(button("Change Milk"));
    fireEvent.click(await screen.findByRole("button", { name: "Remove from the list" }));
    await waitFor(() => expect(screen.queryByRole("checkbox", { name: "Milk, 2 l" })).not.toBeInTheDocument());
    await waitFor(() => expect(items).toEqual([BREAD]));
    act(() => noAnswer());
    fireEvent.click(button("Undo"));
    expect(await line("Milk, 2 l")).toBeInTheDocument();
  });

  test("finishing leads to the add form with Groceries, and saves no expense", async () => {
    items = [{ ...MILK, ticked: true }, BREAD];
    await open();
    fireEvent.click(button("Finish shopping"));
    expect(screen.getByTestId("finish-text")).toHaveTextContent("1 product done. 1 product stays on the list.");
    await waitFor(() => expect(button("Finish and add the expense")).toBeEnabled());
    fireEvent.click(button("Finish and add the expense"));
    expect(await screen.findByText("the expenses page")).toBeInTheDocument();
    expect(asked).toEqual([12]);
    await waitFor(() => expect(items).toEqual([BREAD]));
    expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual(["/groups/1/shopping/changes/"]);
  });

  test("a household that hides Groceries gets the form without a category", async () => {
    items = [{ ...MILK, ticked: true }];
    const hidden = tree.map((p) => ({ ...p, children: p.children.map((k) => (k.name === "Groceries" ? { ...k, hidden: true } : k)) }));
    await open({ "GET /categories/": () => ({ json: hidden }) });
    fireEvent.click(button("Finish shopping"));
    await waitFor(() => expect(button("Finish and add the expense")).toBeEnabled());
    fireEvent.click(button("Finish and add the expense"));
    await screen.findByText("the expenses page");
    expect(asked).toEqual([undefined]);
  });

  test("offline everything works and says how much waits; a full device says so and keeps the text", async () => {
    await open();
    act(() => noAnswer());
    fireEvent.click(await line("Milk, 2 l"));
    expect(await screen.findByTestId("shopping-waits")).toHaveTextContent("1 change waits to be sent.");
    expect(within(screen.getByTestId("shopping-done")).getByRole("checkbox")).toBeChecked();
    store.putChanges = () => Promise.reject(Object.assign(new Error(), { name: "QuotaExceededError" }));
    type("salt");
    fireEvent.click(button("Add"));
    expect(await screen.findByText(/This device is full/)).toBeInTheDocument();
    expect(field("Add a product").value).toBe("salt");
    expect(screen.queryByRole("checkbox", { name: "salt" })).not.toBeInTheDocument();
    expect(sent()).toEqual([]);
  });

  test("a change of a line that is gone is said, with the way to add it", async () => {
    result = (c) => (c.type === "edit" ? { result: "gone", code: null } : { result: "done", code: null });
    await open();
    fireEvent.click(button("Change Milk"));
    fireEvent.change(await screen.findByLabelText("Product"), { target: { value: "Cream" } });
    fireEvent.click(button("Save"));
    const notice = await screen.findByTestId("shopping-not-taken");
    expect(notice).toHaveTextContent("“Cream, 2 l” was not saved: the product was bought or removed meanwhile.");
    fireEvent.click(within(notice).getByRole("button", { name: "Add it" }));
    expect(await line("Cream, 2 l")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId("shopping-not-taken")).not.toBeInTheDocument());
  });

  test("a refused product stays, with Try again and Remove", async () => {
    result = () => ({ result: "refused", code: "list_full" });
    await open();
    type("salt");
    fireEvent.click(button("Add"));
    const notice = await screen.findByTestId("shopping-not-taken");
    expect(notice).toHaveTextContent("Not added: salt. The list is full.");
    result = () => ({ result: "done", code: null });
    fireEvent.click(within(notice).getByRole("button", { name: "Try again" }));
    expect(await line("salt")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId("shopping-not-taken")).not.toBeInTheDocument());
  });

  test("a failed load can be tried again", async () => {
    let down = true;
    calls = mockApi(api({ "GET /groups/1/shopping/": () => (down ? { status: 500, json: { code: "error", detail: "no" } } : { json: { revision, items } }) }));
    renderWith(page(), "/g/1/shopping");
    const retry = await screen.findByRole("button", { name: /Retry|Try again/ });
    down = false;
    fireEvent.click(retry);
    expect(await line("Milk, 2 l")).toBeInTheDocument();
  });

  test("an empty list says what to do", async () => {
    items = [];
    await open();
    expect(screen.getByText(/Nothing to buy/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Finish shopping" })).not.toBeInTheDocument();
  });

  test("without the switch the address leads to the expenses and asks for no list", async () => {
    calls = mockApi(api());
    renderWith(page(makeGroup({ pantry_on: false })), "/g/1/shopping");
    expect(await screen.findByText("the expenses page")).toBeInTheDocument();
    expect(calls.filter((c) => c.path.includes("shopping"))).toEqual([]);
  });
});

// ---- two phones ----

test("the list is asked for every 5 seconds, and not while there is no connection", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  await open();
  const reads = () => calls.filter((c) => c.path === "/groups/1/shopping/").length;
  const before = reads();
  items = [...items, item("s", "Salt")];
  revision++;
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(reads()).toBe(before + 1);
  expect(await line("Salt")).toBeInTheDocument();
  act(() => noAnswer());
  const then = reads();
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(reads()).toBe(then);
});

test("an answer that left before my tick does not take it back", async () => {
  const { qc } = await open();
  const old = { json: { revision, items } };
  let late: ((r: unknown) => void) | null = null;
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (late === null && url.endsWith("/shopping/")) return new Promise((r) => (late = r));
    return real(url, init);
  });
  void qc.invalidateQueries({ queryKey: shoppingKey(1) });
  await waitFor(() => expect(late).not.toBeNull());
  fireEvent.click(await line("Milk, 2 l"));
  await waitFor(() => expect(shoppingSnapshot().rows).toEqual([]));
  await act(async () => late!(new Response(JSON.stringify(old.json), { status: 200 })));
  expect(within(screen.getByTestId("shopping-done")).getByRole("checkbox", { name: "Milk, 2 l" })).toBeChecked();
});

// ---- the switch and the way there ----

test("the tab and the section exist only with the switch", () => {
  expect(groupTabs(false, true).map(([p]) => p)).toEqual(["expenses", "shopping", "balances", "insights", "recurring", "settings"]);
  expect(groupTabs(true, true).map(([p]) => p)).toContain("shopping");
  expect(groupTabs(false).map(([p]) => p)).not.toContain("shopping");
  expect(groupSections(false, true).map(([p]) => p)).toContain("shopping");
  expect(groupSections(false).map(([p]) => p)).not.toContain("shopping");
});

test("the switch is saved alone, and a guest can only look at it", async () => {
  let who: unknown = ME;
  calls = mockApi(api({ "GET /me": () => ({ json: who }), "PATCH /groups/1/": ({ body }) => ({ json: { ...GROUP, ...body } }) }));
  const view = renderWith(<PantryCard group={makeGroup({ pantry_on: false })} />);
  const box = await screen.findByLabelText("Pantry & meals");
  await waitFor(() => expect(box).toBeEnabled());
  fireEvent.click(box);
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ pantry_on: true }));
  view.unmount();
  who = { authenticated: false, guest_memberships: [1], profile: null };
  renderWith(<PantryCard group={GROUP} />);
  expect(await screen.findByText(/Sign in with an account/)).toBeInTheDocument();
  expect(screen.getByLabelText("Pantry & meals")).toBeDisabled();
});

test.each([["home", true], ["other", true], ["trip", false]])("the create page offers it for %s: %s", async (kind, offered) => {
  calls = mockApi(api({ "POST /groups/": ({ body }) => ({ status: 201, json: { ...GROUP, ...body } }) }));
  renderWith(<Groups />, "/groups");
  fireEvent.click(await screen.findByRole("button", { name: /New group/ }));
  const form = screen.getByRole("dialog", { name: "New group" });
  fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Flat" } });
  fireEvent.click(within(form).getByLabelText("Pantry & meals")); // switched on before the type is chosen
  fireEvent.change(within(form).getByLabelText("Group type"), { target: { value: kind } });
  expect(within(form).queryByLabelText("Pantry & meals") !== null).toBe(offered);
  fireEvent.click(within(form).getByRole("button", { name: "Create group" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  expect("pantry_on" in calls.find((c) => c.method === "POST")!.body!).toBe(offered);
});

test("the desktop's add form opens with the category of the shopping trip", async () => {
  setWidth(1280);
  calls = mockApi(api({ "GET /groups/1/category-defaults/": () => ({ json: {} }), "GET /groups/1/descriptions/": () => ({ json: [] }), "POST /groups/1/expenses/": () => ({ status: 201, json: row() }) }));
  renderWith(<AddExpensePanel groupId={1} category={11} onClose={() => {}} onSaved={() => {}} />);
  fireEvent.change(await screen.findByLabelText(/^Amount/), { target: { value: "12.50" } });
  fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Market" } });
  fireEvent.click(button("Save"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ category: 11 }));
});

// ---- where waiting changes are said ----

const waits = (over: Partial<WaitingChange> = {}): WaitingChange => ({ v: 2, id: "w", n: 1, groupId: 1, groupName: "Home", memberId: 1, owner: 1, change: { type: "tick", items: ["m"] }, state: "waiting", ...over });
async function put(...rows: WaitingChange[]) {
  await store.settleChanges([], rows);
  await act(() => loadShopping());
}
function SignOut({ done }: { done: () => void }) {
  const leaving = useAskBeforeSignOut(done);
  return (
    <>
      <button onClick={leaving.ask}>Sign me out</button>
      {leaving.question}
    </>
  );
}

test("signing out asks when changes are not sent, and not when nothing waits", async () => {
  calls = mockApi(api());
  const done = vi.fn();
  renderWith(<SignOut done={done} />);
  await put(waits(), waits({ id: "x", n: 2 }));
  fireEvent.click(button("Sign me out"));
  expect(await screen.findByText(/2 changes to shopping lists are not sent yet. Signing out deletes them./)).toBeInTheDocument();
  expect(done).not.toHaveBeenCalled();
  fireEvent.click(button("Send now"));
  await waitFor(() => expect(shoppingSnapshot().rows).toEqual([]));
  expect(await screen.findByText("Everything here is sent.")).toBeInTheDocument();
});

test("without access the groups page says what was not sent; somebody else sees only a number", async () => {
  calls = mockApi(api());
  const view = renderWith(<WaitingSummary />);
  await put(waits({ state: "lost", reason: "You no longer have access to Home." }));
  const card = await screen.findByTestId("lost-shopping");
  expect(card).toHaveTextContent("You no longer have access to Home. 1 change to its shopping list was not sent.");
  expect(screen.queryByTestId("others-shopping")).not.toBeInTheDocument();
  fireEvent.click(within(card).getByRole("button", { name: "Discard" }));
  await waitFor(() => expect(store.rows.size).toBe(0));
  view.unmount();

  mockApi(api({ "GET /me": () => ({ json: { authenticated: false, guest_memberships: [], profile: null } }) }));
  renderWith(<OthersRows />);
  await put(waits({ change: { type: "add", item: "s", name: "Secret" } }));
  const others = await screen.findByTestId("others-shopping");
  expect(others).toHaveTextContent("1 change to a shopping list waits on this device.");
  expect(document.body).not.toHaveTextContent("Secret");
});

test("the app sends what waits when it starts, on whichever page", async () => {
  calls = mockApi(api());
  await store.putChanges([waits()]);
  renderWith(<ConnectionWatch />);
  await waitFor(() => expect(sent()).toMatchObject([{ type: "tick", items: ["m"] }]));
  await waitFor(() => expect(store.rows.size).toBe(0));
});
