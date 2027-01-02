// Ticket 094: the pantry page and the sheet that fills it, on both layouts. The server here predicts like the device.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import path from "node:path";
import { Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import PantryPage from "./components/Pantry";
import ShoppingPage from "./components/ShoppingList";
import { groupSections } from "./desktop/Sidebar";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { noAnswer, serverAnswered } from "./lib/connection";
import { localToday } from "./lib/dates";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import { clearDevice } from "./lib/outbox";
import { addDays, applyAll, knowledge, type AnyChange, type Both, type Pack, type PantryData } from "./lib/pantry";
import type { ShoppingItem } from "./lib/shopping";
import { clearShopping } from "./lib/shoppingQueue";
import { QUIET_FOR_DAYS, switchStillThere } from "./lib/stillThere";
import { LOOK_EVERY_MS } from "./pages/useShopping";

const ME = { authenticated: true, guest_memberships: [], profile: { id: 1, main_group_id: 1, display_name: "Ann" } };
const GROUP = makeGroup({ pantry_on: true });
const day = (n: number) => addDays(localToday(), n);
const TYPICAL: PantryData["typical"] = [
  { section: "dairy", fridge: 14, freezer: 90, cupboard: 14, opened: 4 },
  { section: "dry", fridge: 365, freezer: 365, cupboard: 365, opened: 60 },
];
const pack = (uid: string, name: string, over: Partial<Pack> = {}): Pack => ({
  uid,
  name,
  amount_milli: null,
  unit: "",
  little: false,
  place: "fridge",
  best_before: null,
  since: day(0),
  opened_on: null,
  touched_on: null,
  section: "dairy",
  ...over,
});
const row = (uid: string, name: string, over: Partial<ShoppingItem> = {}): ShoppingItem => ({ uid, name, amount_milli: null, unit: "", note: "", ticked: false, section: "dairy", food: true, place: "fridge", ...over });
const LITRES = { amount_milli: 2_000_000, unit: "ml" } as const;
const MILK = pack("m", "Milk", LITRES);
const PASTA = pack("p", "Pasta", { amount_milli: 500_000, unit: "g", place: "cupboard", section: "dry" });

let store: MemoryStore;
let world: { items: ShoppingItem[]; packs: Pack[]; products: PantryData["products"] };
let revision: number;
let result: (c: AnyChange) => { result: string; code: string | null };
let calls: Call[];
let gone: Pack[];

const pantryNow = (): PantryData => ({ revision, items: world.packs, products: world.products, typical: TYPICAL });
const both = (): Both => ({ items: world.items, pantry: pantryNow() });

function api(extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: ME }),
    "GET /health": () => ({ json: { ok: true } }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/shopping/": () => ({ json: { revision, items: world.items } }),
    "GET /groups/1/pantry/": () => ({ json: pantryNow() }),
    "GET /groups/1/shopping/suggestions/": () => ({ json: [{ name: "Oat milk", section: "dairy", food: true, place: "fridge" }, { name: "Milk", section: "dairy", food: true, place: "fridge" }] }),
    "POST /groups/1/shopping/changes/": ({ body }) => {
      const results = (body!.changes as (AnyChange & { id: string })[]).map((c) => {
        const r = result(c);
        if (r.result === "done") {
          // The real server remembers packs that are gone, and where a product belongs.
          const named = "items" in c ? gone.filter((p) => c.items.includes(p.uid)) : [];
          const was = world.packs;
          const after = applyAll(both(), [{ change: c, packs: c.type === "back" || c.type === "relist" ? named : undefined }], knowledge(world.items));
          world = { items: after.items, packs: after.pantry!.items, products: after.pantry!.products };
          gone.push(...was.filter((p) => !world.packs.some((x) => x.uid === p.uid)));
        }
        revision++;
        return { id: c.id, ...r };
      });
      return { json: { results, list: { revision, items: world.items }, pantry: pantryNow() } };
    },
    ...extra,
  };
}
const page = (group: GroupDetail = GROUP) => (
  <Routes>
    <Route path="/g/1" element={<Outlet context={group} />}>
      <Route path="shopping" element={<ShoppingPage />} />
      <Route path="pantry" element={<PantryPage />} />
      <Route path="expenses" element={<p>the expenses page</p>} />
    </Route>
  </Routes>
);
async function open(at: "pantry" | "shopping" = "pantry", extra: ApiRoutes = {}) {
  calls = mockApi(api(extra));
  const got = renderWith(page(), `/g/1/${at}`);
  await screen.findByTestId(at === "pantry" ? "pantry" : "shopping-open");
  return got;
}
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const type = (text: string, label = "Add to the pantry") => fireEvent.change(field(label), { target: { value: text } });
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const press = (name: string | RegExp) => fireEvent.click(button(name));
const sent = () => calls.filter((c) => c.method === "POST").flatMap((c) => c.body!.changes as AnyChange[]);
/** Name, amount and dates of every line, as a person reads them. */
const shown = () => screen.queryAllByTestId("pantry-line").map((l) => within(l).getAllByRole("button")[0].textContent);
const notice = () => screen.findAllByRole("status").then((all) => all.map((s) => s.textContent).join());

beforeEach(() => {
  store = new MemoryStore();
  setStoreForTests(store);
  serverAnswered();
  localStorage.clear();
  world = { items: [], packs: [MILK, PASTA], products: [] };
  revision = 5;
  gone = [];
  result = () => ({ result: "done", code: null });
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

  // ---- what is there ----

  test("packs stand in their places, and use soon is on top and nowhere else", async () => {
    world.packs = [MILK, PASTA, pack("y", "Yogurt", { best_before: day(1) }), pack("o", "Cream", { since: day(-12) }), pack("x", "Xyzzy", { section: "other", place: "freezer" })];
    await open();
    const soon = within(screen.getByTestId("use-soon"));
    expect(soon.getAllByTestId("pantry-line").map((l) => within(l).getAllByRole("button")[0].textContent)).toEqual([
      expect.stringMatching(/^YogurtBest before /),
      expect.stringMatching(/^CreamEstimate: about /),
    ]);
    expect(soon.getByText(/An estimate is a typical time/)).toBeInTheDocument();
    expect(shown()).toHaveLength(5);
    for (const [place, name] of [["Fridge", "Milk"], ["Freezer", "Xyzzy"], ["Cupboard", "Pasta"]]) {
      const names = within(screen.getByRole("region", { name: place })).getAllByTestId("pantry-line");
      expect(names.map((l) => l.textContent)).toEqual([expect.stringContaining(name)]);
    }
  });

  test("an empty pantry says what to do; a failed load can be tried again", async () => {
    world.packs = [];
    let fails = true;
    calls = mockApi(api({ "GET /groups/1/pantry/": () => (fails ? { status: 500, json: {} } : { json: pantryNow() }) }));
    renderWith(page(), "/g/1/pantry");
    const retry = await screen.findByRole("button", { name: /retry|try again/i });
    expect(screen.queryByText(/Nothing here yet/)).toBeNull();
    fails = false;
    fireEvent.click(retry);
    expect(await screen.findByText(/Nothing here yet/)).toBeInTheDocument();
  });

  // ---- typing ----

  test("a typed product goes into its usual place, and only a chosen one is sent", async () => {
    await open();
    type("oat milk 1 l");
    expect([field("Product").value, field("Amount").value]).toEqual(["oat milk", "1"]);
    expect(button("Fridge")).toHaveAttribute("aria-pressed", "true");
    press("Add");
    await waitFor(() => expect(field("Add to the pantry").value).toBe(""));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toMatchObject({ type: "put", name: "oat milk", amount_milli: 1_000_000, unit: "ml", best_before: null, on: day(0) });
    expect(sent()[0]).not.toHaveProperty("place");

    type("bread");
    press("Freezer");
    fireEvent.change(field("Best before (optional)"), { target: { value: day(9) } });
    press("Add");
    await waitFor(() => expect(sent()).toHaveLength(2));
    expect(sent()[1]).toMatchObject({ name: "bread", place: "freezer", best_before: day(9) });
  });

  test("a product that is marked as not food asks first", async () => {
    world.products = [{ name: "Soap", food: false, always_have: false }];
    await open();
    type("soap");
    expect(screen.getByTestId("not-food")).toHaveTextContent("soap is marked as not food.");
    expect(button("Add")).toBeDisabled();
    press("It is food");
    await waitFor(() => expect(button("Add")).toBeEnabled());
    press("Add");
    await waitFor(() => expect(sent().map((c) => c.type)).toEqual(["product", "put"]));
  });

  // ---- one tap ----

  test("used up offers the list, and Undo brings it back", async () => {
    await open();
    press("Milk: used up");
    await waitFor(() => expect(shown()).toEqual([expect.stringContaining("Pasta")]));
    expect(await notice()).toContain("Milk is used up");
    press("Put on the list");
    await waitFor(() => expect(world.items.map((r) => r.name)).toEqual(["Milk"]));
    expect(await notice()).toContain("Milk is on the shopping list");
    press("Undo");
    await waitFor(() => expect(world.items).toEqual([]));

    press("Pasta: used up");
    await waitFor(() => expect(shown()).toEqual([]));
    press("Undo");
    await waitFor(() => expect(shown()).toEqual([expect.stringContaining("Pasta")]));
  });

  test("the last one of an always-have product is on the list by itself, and Undo takes both back", async () => {
    world.products = [{ name: "milk", food: null, always_have: true }];
    await open();
    press("Milk: used up");
    await waitFor(() => expect(world.items.map((r) => r.name)).toEqual(["Milk"]));
    expect(await notice()).toContain("Milk is used up and on the shopping list");
    expect(screen.queryByRole("button", { name: "Put on the list" })).toBeNull();
    press("Undo");
    await waitFor(() => expect([world.items.length, world.packs.length]).toEqual([0, 2]));
  });

  test("half left sends what is left, and without an amount it is little left", async () => {
    world.packs = [MILK, pack("b", "Butter")];
    await open();
    press("Milk: half left");
    await waitFor(() => expect(shown()).toEqual(expect.arrayContaining([expect.stringContaining("1 l")])));
    press("Undo");
    await waitFor(() => expect(shown()).toEqual(expect.arrayContaining([expect.stringContaining("2 l")])));
    press("Butter: little left");
    await waitFor(() => expect(shown()).toEqual(expect.arrayContaining([expect.stringContaining("little left")])));
    expect(screen.queryByRole("button", { name: "Butter: little left" })).toBeNull(); // nothing left to say
    await waitFor(() => expect(sent()).toHaveLength(3));
    expect(sent()[0]).toMatchObject({ type: "left", amount_milli: 1_000_000, unit: "ml" });
    expect(sent()[2]).toMatchObject({ type: "left", little: true });
  });

  test("opened is said with its day, and can be taken back", async () => {
    await open();
    press("Milk: opened");
    await waitFor(() => expect(shown()).toEqual(expect.arrayContaining([expect.stringMatching(/opened \d+ \w+ · Estimate: about/)])));
    expect(screen.queryByRole("button", { name: "Milk: opened" })).toBeNull();
    press("Undo");
    await waitFor(() => expect(button("Milk: opened")).toBeInTheDocument());
  });

  // ---- the form ----

  test("the form changes a pack, and always have is remembered for the product", async () => {
    await open();
    press("Change Milk, 2 l");
    fireEvent.change(field("Amount"), { target: { value: "1,5" } });
    press("Cupboard");
    fireEvent.change(field("Best before (optional)"), { target: { value: day(30) } });
    fireEvent.click(field("Always have it"));
    press("Save");
    await waitFor(() => expect(sent().map((c) => c.type)).toEqual(["pantry_edit", "product"]));
    expect(sent()[0]).toMatchObject({ items: ["m"], name: "Milk", amount_milli: 1_500_000, place: "cupboard", best_before: day(30), little: false });
    expect(world.products).toEqual([{ name: "Milk", food: null, always_have: true }]);
  });

  test("saving a form in which nothing was changed sends nothing", async () => {
    await open();
    press("Change Milk, 2 l");
    press("Save");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save" })).toBeNull());
    expect(sent()).toEqual([]);
  });

  test("removed is not used up, and not food takes every pack out", async () => {
    world.products = [{ name: "Milk", food: null, always_have: true }];
    world.packs = [MILK, pack("n", "Milk", LITRES), PASTA];
    await open();
    fireEvent.click(screen.getAllByRole("button", { name: "Change Milk, 2 l" })[0]);
    press("Remove from the pantry");
    await waitFor(() => expect(world.packs).toHaveLength(2));
    press("Change Pasta, 500 g");
    press("Not food");
    await waitFor(() => expect(world.packs.map((p) => p.name)).toEqual(["Milk"]));
    expect(world.items).toEqual([]);
  });

  test("remembered products can be taken back", async () => {
    world.products = [{ name: "Milk", food: null, always_have: true }, { name: "Soap", food: false, always_have: false }];
    await open();
    press("Remembered products");
    press("Remove Milk from “Always at home”");
    press("Remove Soap from “Not food”");
    await waitFor(() => expect(sent()).toHaveLength(2));
    expect(world.products).toEqual([{ name: "Soap", food: true, always_have: false }]);
    await waitFor(() => expect(screen.getAllByText(/^No product yet/)).toHaveLength(2));
  });

  // ---- still there? ----

  const OLD = ["Ab", "Bc", "Cd", "De", "Ef", "Fg"].map((name, i) => pack(name, name, { since: day(-100 + i), section: "other" }));

  test("still there asks about five at most, does not refill, and rests for a week", async () => {
    world.packs = OLD;
    const first = await open();
    const card = () => within(screen.getByTestId("still-there"));
    expect(card().getAllByRole("listitem")).toHaveLength(5);
    expect(card().queryByText("Fg")).toBeNull();
    fireEvent.click(card().getByRole("button", { name: "Ab: yes" }));
    await waitFor(() => expect(card().getAllByRole("listitem")).toHaveLength(4));
    fireEvent.click(card().getByRole("button", { name: "Bc: no, used up" }));
    await waitFor(() => expect(card().getAllByRole("listitem")).toHaveLength(3));
    await waitFor(() => expect(world.packs.find((p) => p.uid === "Ab")!.touched_on).toBe(day(0)));
    expect(world.packs.some((p) => p.uid === "Bc")).toBe(false);
    fireEvent.click(card().getByRole("button", { name: "Not now" }));
    expect(screen.queryByTestId("still-there")).toBeNull();
    first.unmount();

    await open();
    expect(screen.queryByTestId("still-there")).toBeNull();
    localStorage.setItem("sharelo.stillThere.1", day(-QUIET_FOR_DAYS));
    screen.getByTestId("pantry");
  });

  test("still there comes again after a week, and not when it is switched off", async () => {
    world.packs = OLD;
    localStorage.setItem("sharelo.stillThere.1", day(-QUIET_FOR_DAYS));
    const first = await open();
    fireEvent.click(within(screen.getByTestId("still-there")).getByRole("button", { name: "Don't ask again" }));
    first.unmount();
    const second = await open();
    expect(screen.queryByTestId("still-there")).toBeNull();
    press("Remembered products");
    expect(field("Ask “Still there?”").checked).toBe(false);
    fireEvent.click(field("Ask “Still there?”"));
    second.unmount();
    await open();
    expect(screen.getByTestId("still-there")).toBeInTheDocument();
  });

  // ---- offline, refused, gone ----

  test("offline everything works and waits; a full device says so and keeps the text", async () => {
    await open();
    act(() => noAnswer());
    press("Milk: used up");
    await waitFor(() => expect(shown()).toEqual([expect.stringContaining("Pasta")]));
    expect(await screen.findByTestId("shopping-waits")).toHaveTextContent("1 change waits to be sent. You can close the app");
    store.putChanges = () => Promise.reject(new DOMException("full", "QuotaExceededError"));
    type("salt");
    press("Add");
    expect(await screen.findByText(/This device is full/)).toBeInTheDocument();
    expect(field("Add to the pantry").value).toBe("salt");
    expect(sent()).toEqual([]);
  });

  test("a change of a pack that is gone is said, with the way to add it", async () => {
    await open();
    result = (c) => (c.type === "pantry_edit" ? { result: "gone", code: null } : { result: "done", code: null });
    press("Change Milk, 2 l");
    fireEvent.change(field("Product"), { target: { value: "Oat milk" } });
    press("Save");
    expect(await screen.findByTestId("shopping-not-taken")).toHaveTextContent("“Oat milk, 2 l” was not saved: the product was used up or removed meanwhile.");
    press("Add it");
    await waitFor(() => expect(screen.queryByTestId("shopping-not-taken")).toBeNull());
    expect(sent().at(-1)).toMatchObject({ type: "put", name: "Oat milk", amount_milli: 2_000_000, place: "fridge" });
  });

  test("a product the other phone marked as not food is refused, and can be food after all", async () => {
    await open();
    result = (c) => (c.type === "put" ? { result: "refused", code: "not_food" } : { result: "done", code: null });
    type("soap");
    press("Add");
    expect(await screen.findByTestId("shopping-not-taken")).toHaveTextContent("Not added to the pantry: soap. It is marked as not food.");
    result = () => ({ result: "done", code: null });
    press("It is food");
    await waitFor(() => expect(screen.queryByTestId("shopping-not-taken")).toBeNull());
    // The mark has to go first, or the product is refused again.
    expect(sent().map((c) => c.type)).toEqual(["put", "product", "put"]);
    expect(world.packs.map((p) => p.name)).toContain("soap");
  });

  // ---- the sheet that fills it ----

  const TICKED = [row("a", "Milk", { ...LITRES, ticked: true }), row("b", "Bread", { ticked: true, section: "bakery", place: "cupboard" }), row("c", "Washing powder", { ticked: true, section: "household", food: false, place: "cupboard" })];
  async function sheet() {
    world = { items: TICKED, packs: [], products: [] };
    await open("shopping");
    press("Finish shopping");
    await screen.findByTestId("finish-text");
  }
  const finished = () => sent().find((c) => c.type === "finish") as Extract<AnyChange, { type: "finish"; put: unknown }>;

  test("without a correction one tap brings all food home, and nothing else", async () => {
    await sheet();
    expect(screen.getAllByTestId("finish-line")).toHaveLength(2);
    expect(screen.getByTestId("finish-not-food")).toHaveTextContent("Washing powder");
    press("Finish");
    await waitFor(() => expect(world.packs.map((p) => [p.name, p.amount_milli, p.place])).toEqual([["Milk", 2_000_000, "fridge"], ["Bread", null, "cupboard"]]));
    expect(finished().items).toEqual(["a", "b", "c"]);
    expect(finished().put.every((a) => !("place" in a))).toBe(true);
    expect(await notice()).toContain("Shopping finished, 2 in the pantry");
  });

  test("a line can be corrected or left out", async () => {
    await sheet();
    press("Correct Milk");
    fireEvent.change(field("Product"), { target: { value: "Oat milk" } });
    fireEvent.change(field("Amount"), { target: { value: "x" } });
    expect(screen.getByRole("alert")).toHaveTextContent("Milk: Enter an amount");
    expect(button("Finish")).toBeDisabled();
    fireEvent.change(field("Amount"), { target: { value: "1" } });
    press("Freezer");
    fireEvent.change(field("Best before (optional)"), { target: { value: day(4) } });
    fireEvent.click(field("Bread into the pantry"));
    press("Finish");
    await waitFor(() => expect(finished()).toBeDefined());
    expect(finished().put).toEqual([{ item: expect.any(String), items: ["a"], name: "Oat milk", amount_milli: 1_000_000, unit: "ml", best_before: day(4), place: "freezer" }]);
    expect(finished().items).toHaveLength(3); // all are finished
  });

  test("not food is remembered at once, and it is food after all", async () => {
    await sheet();
    press("Correct Bread");
    press("Not food");
    await waitFor(() => expect(screen.getByTestId("finish-not-food")).toHaveTextContent("Bread"));
    press("Washing powder: it is food");
    await waitFor(() => expect(screen.getAllByTestId("finish-line")).toHaveLength(2));
    press("Finish");
    await waitFor(() => expect(world.packs.map((p) => p.name)).toEqual(["Milk", "Washing powder"]));
    expect(world.products).toEqual([{ name: "Bread", food: false, always_have: false }, { name: "Washing powder", food: true, always_have: false }]);
  });

  test("a line ticked while the sheet is open is not finished", async () => {
    await sheet();
    const late = row("d", "Salt", { ticked: true });
    world.items = [...world.items, late];
    revision++;
    press("Finish");
    await waitFor(() => expect(world.items).toEqual([late]));
  });

  test("a list that the app of 093 saved has neither food nor place, and can be finished", async () => {
    await sheet();
    const { food: _, place: __, ...old } = TICKED[0];
    world.items = [old];
    expect(applyAll({ items: [old], pantry: pantryNow() }, [{ change: { type: "finish", items: ["a"], on: day(0), put: [{ item: "p", items: ["a"], name: "Milk" }] } }]).pantry!.items).toHaveLength(1);
  });
});

// ---- one layout is enough ----

test("the pantry is asked for every 5 seconds, and the other phone's change appears", async () => {
  await open();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  world.packs = [...world.packs, pack("s", "Salt", { section: "other" })];
  revision++;
  await act(async () => void (await vi.advanceTimersByTimeAsync(LOOK_EVERY_MS + 100)));
  await waitFor(() => expect(shown()).toHaveLength(3));
});

test("the switch on top leads to the other half; without Pantry & meals there is neither", async () => {
  setWidth(390);
  await open();
  press("To buy");
  expect(await screen.findByLabelText("Add a product")).toBeInTheDocument();
  press("At home");
  expect(await screen.findByLabelText("Add to the pantry")).toBeInTheDocument();
  expect(groupSections(false, true).map(([p]) => p).slice(0, 3)).toEqual(["expenses", "shopping", "pantry"]);
  expect(groupSections(false).map(([p]) => p)).not.toContain("pantry");
});

test("without the switch the address leads to the expenses and asks for no pantry", async () => {
  calls = mockApi(api());
  renderWith(page(makeGroup({ pantry_on: false })), "/g/1/pantry");
  expect(await screen.findByText("the expenses page")).toBeInTheDocument();
  expect(calls.some((c) => c.path.includes("/pantry/"))).toBe(false);
});

test("still there without a storage simply asks", async () => {
  world.packs = [pack("a", "Ab", { since: day(-100) })];
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new Error("refused");
  });
  await open();
  expect(screen.getByTestId("still-there")).toBeInTheDocument();
  switchStillThere(1, false);
  vi.restoreAllMocks();
});

// ---- no promise about food ----

/** Whole words, in what a person can read: strings, templates and the text between tags. */
const PROMISES = /\b(spoil(s|ed|t)?|expire(s|d)?|safe|safely|unsafe|good|bad|edible|eat(able)?|throw away|rotten|fresh)\b/i;
export const promises = (text: string): string[] =>
  text
    .split("\n")
    .map((l) => l.replace(/(^|\s)\/\/.*$/, "").replace(/\/\*.*?\*\//g, "").replace(/\{\/\*.*?\*\/\}/g, ""))
    .filter((l) => !/^\s*\*/.test(l) && PROMISES.test(l));

test("no word on the page says whether something can still be eaten", () => {
  for (const file of ["components/Pantry.tsx", "components/FinishShopping.tsx", "components/ProductParts.tsx", "lib/pantry.ts"])
    expect(promises(readFileSync(path.resolve(__dirname, file), "utf8")), file).toEqual([]);
  expect(promises('<p>Still good until Friday.</p>\n// it is safe\nconst a = "Best before";')).toEqual(["<p>Still good until Friday.</p>"]);
});
