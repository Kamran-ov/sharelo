// Ticket 096: the page for meals, on both layouts. The server is faked; its rules are in the backend tests.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import path from "node:path";
import { Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail } from "./api";
import MealsPage from "./components/Meals";
import PantryPage from "./components/Pantry";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { noAnswer, serverAnswered } from "./lib/connection";
import { localToday } from "./lib/dates";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import type { Ingredient, Meal, MealsData, Round } from "./lib/meals";
import { clearDevice } from "./lib/outbox";
import { addDays } from "./lib/pantry";
import { clearShopping } from "./lib/shoppingQueue";
import { ASK_AGAIN_MS } from "./pages/useMeals";

const GROUP = makeGroup({ pantry_on: true });
const day = (n: number) => addDays(localToday(), n);
const ing = (name: string, over: Partial<Ingredient> = {}): Ingredient => ({ name, word: name, amount_milli: null, unit: "", result: "home", lacks_milli: null, lacks_unit: "", kept_for: "", ...over });
const meal = (title: string, over: Partial<Meal> = {}): Meal => ({
  uid: title.toLowerCase().replace(/ /g, "-"),
  title,
  minutes: 20,
  people: 2,
  nearest: false,
  favourite: false,
  not_this: false,
  times_cooked: 0,
  last_cooked_on: null,
  can_cook: true,
  missing: 0,
  forbidden: "",
  soon: [],
  ingredients: [ing("Penne", { word: "pasta", amount_milli: 300_000, unit: "g" }), ing("Salt", { result: "basic" })],
  uses: [{ name: "Penne", packs: ["p"], need_milli: 300_000, have_milli: 1_000_000, unit: "g" }],
  steps: ["Boil the penne."],
  ...over,
});
const LACKS = meal("Creamy penne", { missing: 1, can_cook: false, ingredients: [ing("Penne"), ing("Cream", { result: "missing", lacks_milli: 200_000, lacks_unit: "ml" })] });
const round = (over: Partial<Round> = {}): Round => ({
  uid: "r0",
  people: 2,
  meal: "dinner",
  minutes: 30,
  buy: 0,
  asked_at: "2027-01-02T12:00:00+01:00",
  short: false,
  again: false,
  left_out: { never: [], not_this: 0, time: 0, missing: 0, same: 0 },
  meals: [meal("Penne with spinach", { soon: [{ name: "Spinach", date: day(1), estimate: false }] }), meal("Plain penne")],
  ...over,
});

let ai: { agreed: boolean } | null;
let data: MealsData;
let calls: Call[];

function api(extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: { authenticated: true, guest_memberships: [], profile: { id: 1, main_group_id: 1, display_name: "Ann" }, ai } }),
    "GET /health": () => ({ json: { ok: true } }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/shopping/": () => ({ json: { revision: 1, items: [] } }),
    "GET /groups/1/pantry/": () => ({ json: { revision: 1, items: [], products: [], typical: [] } }),
    "GET /groups/1/shopping/suggestions/": () => ({ json: [] }),
    "POST /groups/1/shopping/changes/": ({ body }) => ({
      json: {
        results: (body!.changes as { id: string }[]).map((c) => ({ id: c.id, result: "done", code: null })),
        list: { revision: 2, items: (body!.changes as { item: string; name: string }[]).map((c) => ({ uid: c.item, name: c.name, amount_milli: null, unit: "", note: "", ticked: false, section: "other", food: true, place: "cupboard" })) },
        pantry: null,
      },
    }),
    "POST /ai/consent": () => {
      ai = { agreed: true };
      return { status: 204, json: null };
    },
    "GET /groups/1/meals/": () => ({ json: data }),
    "POST /groups/1/meals/": () => ({ json: data }),
    "PATCH /groups/1/meals/": () => ({ json: data }),
    "DELETE /groups/1/meals/": () => ({ json: data }),
    "POST /groups/1/meals/rounds/": ({ body }) => {
      data = { ...data, round: round({ uid: body!.id as string }) };
      return { json: data };
    },
    ...extra,
  };
}
const page = (group: GroupDetail) => (
  <Routes>
    <Route path="/g/1" element={<Outlet context={group} />}>
      <Route path="meals" element={<MealsPage />} />
      <Route path="pantry" element={<PantryPage />} />
      <Route path="expenses" element={<p>the expenses page</p>} />
    </Route>
  </Routes>
);
async function open(extra: ApiRoutes = {}) {
  calls = mockApi(api(extra));
  const got = renderWith(page(GROUP), "/g/1/meals");
  await screen.findByRole("button", { name: "Food rules and basics" });
  return got;
}
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const press = (name: string | RegExp) => fireEvent.click(button(name));
const sent = (method: string, end: string) => calls.filter((c) => c.method === method && c.path.endsWith(end));
const ideas = () => within(screen.getByTestId("ideas")).getAllByTestId("meal").map((m) => m.getAttribute("aria-label"));

beforeEach(() => {
  setStoreForTests(new MemoryStore());
  serverAnswered();
  localStorage.clear();
  ai = { agreed: true };
  data = { basics: ["Salt"], never: [], diet: [], dislikes: [], at_home: 3, past: [], kept: [], asking: false, round: null, favourites: [], plan: [] };
});
afterEach(async () => {
  vi.useRealTimers();
  resetWidth();
  await act(async () => {
    clearShopping();
    await clearDevice();
  });
  setStoreForTests(null);
  serverAnswered();
  vi.unstubAllGlobals();
});

// ---- the way to the page ----

const openPantry = async () => {
  calls = mockApi(api());
  renderWith(page(GROUP), "/g/1/pantry");
  await screen.findByTestId("pantry");
  await waitFor(() => expect(sent("GET", "/me").length).toBeGreaterThan(0));
  await act(async () => undefined);
};

test("the pantry leads to the page for who can ask", async () => {
  await openPantry();
  fireEvent.click(await screen.findByRole("button", { name: "What can we cook?" }));
  await screen.findByTestId("ask-meals");
});

test("no way to the page where nobody can ask and nobody did", async () => {
  ai = null;
  await openPantry();
  await waitFor(() => expect(sent("GET", "/meals/")).toHaveLength(1));
  expect(screen.queryByRole("button", { name: "What can we cook?" })).toBeNull();
});

test("the other person finds the ideas and cannot ask", async () => {
  ai = null;
  data.round = round();
  await openPantry();
  fireEvent.click(await screen.findByRole("button", { name: "What can we cook?" }));
  await screen.findByTestId("ideas");
  expect(ideas()).toEqual(["Penne with spinach", "Plain penne"]);
  expect(screen.queryByTestId("ask-meals")).toBeNull();
  expect(button("Plain penne: we cooked this")).toBeEnabled();
});

test("without the pantry there is no page", async () => {
  calls = mockApi(api());
  renderWith(page(makeGroup({ pantry_on: false })), "/g/1/meals");
  await screen.findByText("the expenses page");
});

// ---- asking ----

test("nothing is asked before somebody agrees, and the words name meals and food rules", async () => {
  ai = { agreed: false };
  await open();
  fireEvent.click(await screen.findByRole("button", { name: "Ask for ideas" }));
  const words = await screen.findByTestId("ai-consent");
  for (const part of ["Anthropic", "food rules", "health or beliefs", "somebody else in the group typed them", "language of your browser", "within 30 days"]) expect(words).toHaveTextContent(part);
  expect(sent("POST", "/rounds/")).toHaveLength(0);
  press("I agree, ask for ideas");
  await screen.findByTestId("ideas");
  expect(sent("POST", "/ai/consent")[0].body).toEqual({ version: 2 });
  expect(sent("POST", "/rounds/")).toHaveLength(1);
});

test("the choices are sent, and are there the next time", async () => {
  const first = await open();
  await screen.findByTestId("ask-meals");
  press("One person more");
  press("Lunch");
  press("Any");
  press("Up to 3 to buy");
  press("Ask for ideas");
  await screen.findByTestId("ideas");
  expect(sent("POST", "/rounds/")[0].body).toEqual({ id: expect.any(String), people: 3, meal: "lunch", minutes: null, buy: 3, language: "en" });
  first.unmount();
  await open();
  expect(await screen.findByTestId("people")).toHaveTextContent("3");
  expect(button("Lunch")).toHaveAttribute("aria-pressed", "true");
  expect(button("Up to 3 to buy")).toHaveAttribute("aria-pressed", "true");
});

test("the same question is sent once more when the server says so, and never a third time", async () => {
  await open({
    "POST /groups/1/meals/rounds/": ({ body }) => {
      data = { ...data, round: round({ uid: body!.id as string, short: true, again: true, meals: [meal("Plain penne")] }) };
      return { json: data };
    },
  });
  fireEvent.click(await screen.findByRole("button", { name: "Ask for ideas" }));
  await screen.findByTestId("ideas");
  await waitFor(() => expect(screen.queryByTestId("asking")).toBeNull());
  const asked = sent("POST", "/rounds/");
  expect(asked).toHaveLength(2);
  expect(asked[1].body).toEqual(asked[0].body);
});

test("an unfinished question of before is not asked again by opening the page", async () => {
  data.round = round({ short: true, again: true, meals: [meal("Plain penne")] });
  await open();
  await screen.findByTestId("ideas");
  await act(async () => undefined);
  expect(sent("POST", "/rounds/")).toHaveLength(0);
});

test("when the other phone is asking, its result comes here", async () => {
  let asks = 0;
  await open({
    "POST /groups/1/meals/rounds/": () => {
      data.asking = true;
      return { status: 409, json: { code: "round_running", detail: "round_running: Somebody in this group is asking right now." } };
    },
    "GET /groups/1/meals/": () => {
      if (data.asking && ++asks > 1) data = { ...data, asking: false, round: round() };
      return { json: data };
    },
  });
  fireEvent.click(await screen.findByRole("button", { name: "Ask for ideas" }));
  await screen.findByTestId("asking");
  expect(screen.queryByText(/asking right now/)).toBeNull();
  await waitFor(() => expect(ideas()).toHaveLength(2), { timeout: ASK_AGAIN_MS + 2_000 });
  expect(sent("POST", "/rounds/")).toHaveLength(1);
});

test.each([
  [503, "ai_busy", "Claude is busy."],
  [504, "ai_timeout", "It took too long."],
  [502, "ai_answer_unusable", "Claude gave no useful ideas."],
  [429, "ai_month_limit", "This server has used its money."],
  [429, "ai_day_limit", "You have asked Claude 20 times today."],
])("%i %s is said, and the old ideas stay", async (status, code, detail) => {
  data.round = round();
  await open({ "POST /groups/1/meals/rounds/": () => ({ status, json: { code, detail: `${code}: ${detail}` } }) });
  fireEvent.click(await screen.findByRole("button", { name: "Ask for new ideas" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(ideas()).toHaveLength(2);
});

test("an empty pantry says what to do and asks nobody", async () => {
  data.at_home = 0;
  await open();
  expect(await screen.findByTestId("nothing-at-home")).toHaveTextContent("The pantry is empty. Finish a shopping, or type what you have.");
  expect(button("Ask for ideas")).toBeDisabled();
});

test("what is kept and what is not counted is named", async () => {
  Object.assign(data, { at_home: 0, kept: [{ name: "Penne", amount_milli: 300_000, unit: "g" }, { name: "Rice", amount_milli: null, unit: "" }], past: [{ name: "Yogurt", best_before: "2027-01-01" }] });
  await open();
  const ask = await screen.findByTestId("ask-meals");
  expect(ask).toHaveTextContent("Kept for your plan: Penne (300 g), Rice");
  expect(ask).toHaveTextContent("Not counted: Yogurt, best before was 1 Jan");
  expect(ask).toHaveTextContent("Nothing is left to cook with.");
});

// ---- the ideas ----

test.each([390, 1440])("an idea says why, what is there, and opens its steps, at %i px", async (width) => {
  setWidth(width);
  data.round = round();
  await open();
  const [first] = within(screen.getByTestId("ideas")).getAllByTestId("meal");
  expect(first).toHaveTextContent("Uses Spinach (best before tomorrow)");
  expect(first).toHaveTextContent("At home: Penne");
  expect(first).toHaveTextContent("From your basics: Salt");
  expect(first).not.toHaveTextContent("Boil the penne.");
  press("Penne with spinach: show steps");
  expect(first).toHaveTextContent("Boil the penne.");
  expect(first).toHaveTextContent("Penne · for: pasta");
  expect(first).toHaveTextContent("Made by a computer. Check the steps, and look at each product before you use it.");
});

test("not enough at home is said, with the nearest idea", async () => {
  data.round = round({ short: true, meals: [{ ...LACKS, nearest: true }], left_out: { never: [{ name: "nuts", meals: 1 }], not_this: 0, time: 0, missing: 2, same: 0 } });
  await open();
  expect(screen.getByTestId("not-enough")).toHaveTextContent("There is not enough at home.");
  const nearest = within(screen.getByTestId("nearest"));
  expect(nearest.getByTestId("meal")).toHaveTextContent("Missing: Cream (not at home)");
  expect(screen.getByTestId("ideas")).toHaveTextContent("Left out: 1 meal with nuts and 2 meals that need more than that.");
});

test("missing products go on the list once", async () => {
  data.round = round({ buy: 3, meals: [LACKS] });
  await open();
  fireEvent.click(await screen.findByRole("button", { name: "Creamy penne: put them on the list" }));
  await screen.findByText("On the list");
  const [change] = sent("POST", "/changes/")[0].body!.changes as Record<string, unknown>[];
  expect(change).toMatchObject({ type: "add", name: "Cream", amount_milli: 200_000, unit: "ml" });
  expect(screen.getByText("Cream is on the shopping list")).toBeVisible();
});

test("not this can be taken back", async () => {
  data.round = round();
  await open();
  press("Plain penne: not this");
  const notice = await screen.findByText("Plain penne is not suggested for 30 days");
  expect(sent("PATCH", "/plain-penne/")[0].body).toEqual({ not_this: true });
  fireEvent.click(within(notice.closest("[role=status]")!.parentElement!).getByRole("button", { name: "Undo" }));
  await waitFor(() => expect(sent("PATCH", "/plain-penne/")).toHaveLength(2));
  expect(sent("PATCH", "/plain-penne/")[1].body).toEqual({ not_this: false });
});

test("favourites that can be cooked stand on top, the others below", async () => {
  data.favourites = [meal("Soup", { favourite: true }), { ...LACKS, favourite: true }, meal("Nutty", { favourite: true, can_cook: false, forbidden: "nuts" })];
  await open();
  expect(within(screen.getByTestId("cook-now")).getAllByTestId("meal").map((m) => m.getAttribute("aria-label"))).toEqual(["Soup"]);
  const others = within(screen.getByTestId("other-favourites"));
  expect(others.getByRole("article", { name: "Nutty" })).toHaveTextContent("Contains nuts, which you never use");
  expect(sent("POST", "/rounds/")).toHaveLength(0);
  press("Soup: favourite");
  await waitFor(() => expect(sent("PATCH", "/soup/")[0].body).toEqual({ favourite: false }));
});

// ---- the plan ----

test("a meal is put on a day, and taken off again", async () => {
  data.round = round();
  await open({
    "POST /groups/1/meals/plan/": ({ body }) => {
      data = { ...data, plan: [{ uid: "x1", day: body!.day as string, meal: meal("Plain penne") }] };
      return { json: data };
    },
  });
  press("Plain penne: plan it");
  const days = within(screen.getByRole("group", { name: "A day for Plain penne" })).getAllByRole("button");
  expect(days).toHaveLength(7);
  fireEvent.click(days[1]);
  const planned = await screen.findByTestId("planned");
  expect(sent("POST", "/plan/")[0].body).toEqual({ id: expect.any(String), meal: "plain-penne", day: day(1) });
  expect(planned).toHaveTextContent("Tomorrow");
  press("Plain penne: take it off the plan");
  await waitFor(() => expect(sent("DELETE", "/plan/x1/")).toHaveLength(1));
});

test("a day that is over asks whether it was cooked, and a kept product says for what", async () => {
  data.plan = [
    { uid: "a", day: day(-1), meal: meal("Soup") },
    { uid: "b", day: day(2), meal: meal("Pesto", { missing: 1, can_cook: false, ingredients: [ing("Penne", { result: "kept", kept_for: "Carbonara" })] }) },
  ];
  await open();
  const plan = screen.getByTestId("plan");
  expect(plan).toHaveTextContent("Cooked?");
  expect(within(plan).getByRole("article", { name: "Pesto" })).toHaveTextContent("Penne (kept for Carbonara)");
});

// ---- "We cooked this" ----

const COOKED = (already: boolean) => () => ({ json: { already, list: { revision: 3, items: [] }, pantry: { revision: 3, items: [], products: [], typical: [] }, meals: { ...data, round: round({ meals: [meal("Plain penne", { times_cooked: 1 })] }) } } });

test("we cooked this sends what was used", async () => {
  data.round = round({ meals: [meal("Plain penne")] });
  await open({ "POST /groups/1/meals/plain-penne/cooked": COOKED(false) });
  press("Plain penne: we cooked this");
  const used = await screen.findByLabelText("Penne, used of 1 kg");
  expect(used).toHaveValue("300");
  fireEvent.change(used, { target: { value: "x" } });
  press("Save");
  expect(await screen.findByText(/Enter an amount such as 2 or 1.5 for Penne/)).toBeVisible();
  fireEvent.change(used, { target: { value: "400" } });
  press("Save");
  expect(await screen.findByTestId("cooked-done")).toHaveTextContent("The pantry is up to date.");
  expect(sent("POST", "/cooked")[0].body).toEqual({ after: 0, on: localToday(), used: [{ packs: ["p"], amount_milli: 400_000, unit: "g" }] });
  expect(screen.queryByRole("button", { name: "We cooked it again" })).toBeNull();
});

test("entered by somebody else: nothing changes, and a real second time can be entered", async () => {
  data.round = round({ meals: [meal("Plain penne")] });
  await open({ "POST /groups/1/meals/plain-penne/cooked": COOKED(true) });
  press("Plain penne: we cooked this");
  await screen.findByLabelText("Penne, used of 1 kg");
  press("Save");
  expect(await screen.findByTestId("cooked-done")).toHaveTextContent("Somebody has entered this already. Nothing was changed.");
  press("We cooked it again");
  await screen.findByLabelText("Penne, used of 1 kg");
  press("Save");
  await waitFor(() => expect(sent("POST", "/cooked")).toHaveLength(2));
  expect(sent("POST", "/cooked").map((c) => c.body!.after)).toEqual([0, 1]);
});

// ---- food rules ----

test.each([
  ["a member who was not switched on", null],
  ["somebody who can ask", { agreed: true }],
])("who types a food rule reads that it is sent: %s", async (_, may) => {
  ai = may;
  data.round = round();
  await open();
  press("Food rules and basics");
  const rules = await screen.findByTestId("food-rules");
  expect(rules).toHaveTextContent("These words are sent to Claude, a service of Anthropic, when somebody in this group asks for meal ideas.");
  expect(rules).toHaveTextContent("something about another person only if they agree");
  expect(rules).toHaveTextContent("This is a help and not a guarantee for allergies. Always check the label.");
  expect(rules).toHaveTextContent("Add them in every language your group uses.");
  // And once more at each of the four fields.
  expect(within(rules).getAllByText("Sent to Claude when somebody asks for ideas.")).toHaveLength(4);
});

test("a guest reads it too", async () => {
  data.round = round();
  await open({ "GET /me": () => ({ json: { authenticated: false, guest_memberships: [{ group_id: 1, member_id: 2 }], profile: null, ai: null } }) });
  press("Food rules and basics");
  expect(await screen.findByTestId("food-rules")).toHaveTextContent("These words are sent to Claude, a service of Anthropic");
});

test("rules are changed one word at a time", async () => {
  data.never = ["Peanuts"];
  await open();
  press("Food rules and basics");
  const never = within(await screen.findByRole("region", { name: "Never use" }));
  fireEvent.change(never.getByLabelText("Add to “Never use”"), { target: { value: "Shrimps" } });
  fireEvent.click(never.getByRole("button", { name: "Add" }));
  await waitFor(() => expect(sent("POST", "/rules/")).toHaveLength(1));
  await waitFor(() => expect(never.getByLabelText("Add to “Never use”")).toHaveValue(""));
  fireEvent.click(never.getByRole("button", { name: "Remove Peanuts from “Never use”" }));
  await waitFor(() => expect(sent("POST", "/rules/")).toHaveLength(2));
  press("Vegetarian");
  await waitFor(() => expect(sent("POST", "/rules/")).toHaveLength(3));
  expect(sent("POST", "/rules/").map((c) => c.body)).toEqual([
    { kind: "never", name: "Shrimps", on: true },
    { kind: "never", name: "Peanuts", on: false },
    { kind: "diet", name: "Vegetarian", on: true },
  ]);
});

// ---- the rest ----

test("without a connection the actions are off, and the list still works", async () => {
  data.round = round({ meals: [LACKS] });
  await open();
  await screen.findByTestId("ask-meals");
  act(() => noAnswer());
  expect(button("Ask for new ideas")).toBeDisabled();
  expect(button("Creamy penne: we cooked this")).toBeDisabled();
  expect(button("Creamy penne: plan it")).toBeDisabled();
  expect(button("Creamy penne: put them on the list")).toBeEnabled();
  expect(screen.getByTestId("ask-meals")).toHaveTextContent("This needs internet.");
});

test("a failed loading can be tried again", async () => {
  let fail = true;
  calls = mockApi(api({ "GET /groups/1/meals/": () => (fail ? { status: 500, json: { code: "x", detail: "x" } } : { json: data }) }));
  renderWith(page(GROUP), "/g/1/meals");
  const retry = await screen.findByRole("button", { name: /retry/i });
  fail = false;
  fireEvent.click(retry);
  await screen.findByTestId("ask-meals");
});

test("no word of the page says whether something can still be eaten", () => {
  const words = ["components/Meals.tsx", "lib/meals.ts"].map((f) => readFileSync(path.resolve(__dirname, f), "utf8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "")).join();
  expect(words).not.toMatch(/still (good|fine|safe|edible)|\b(safe|unsafe|edible|expired|spoiled|gone off|throw away)\b|can(not)? be eaten/i);
});
