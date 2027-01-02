// Ticket 095: agreeing, reading and checking a receipt, on both layouts. The server is faked; its rules are in the backend tests.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import type { ExpenseRow, GroupDetail } from "./api";
import { AiConsent } from "./components/ReadReceipt";
import PantryPage from "./components/Pantry";
import { StoredReceipts } from "./components/Receipts";
import ShoppingPage from "./components/ShoppingList";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, row, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { noAnswer, serverAnswered } from "./lib/connection";
import { localToday } from "./lib/dates";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import { clearDevice } from "./lib/outbox";
import { addDays, type Pack } from "./lib/pantry";
import type { ReadLine, Reading } from "./lib/receiptReading";
import type { ShoppingItem } from "./lib/shopping";
import { clearShopping } from "./lib/shoppingQueue";

vi.mock("./lib/receiptImage", async (original) => ({
  ...(await original<typeof import("./lib/receiptImage")>()),
  // jsdom has no canvas; what it does to a photo is tested in lib/receiptImage.test.ts and in the browser.
  prepareReceipt: async (file: File) => ({ kind: file.type === "application/pdf" ? "pdf" : "photo", blob: file }),
}));

const GROUP = makeGroup({ pantry_on: true });
const UID = "11111111-1111-4111-8111-111111111111";
const today = () => localToday();

const line = (name: string, over: Partial<ReadLine> = {}): ReadLine => ({ printed: `${name.toUpperCase()} X`, name, amount_milli: null, unit: "", food: true, sure: true, section: "other", place: "cupboard", ...over });
const item = (uid: string, name: string, over: Partial<ShoppingItem> = {}): ShoppingItem => ({ uid, name, amount_milli: null, unit: "", note: "", ticked: true, section: "other", food: true, place: "cupboard", ...over });
const pack = (name: string, since: string): Pack => ({ uid: `p-${name}`, name, amount_milli: 1_000, unit: "piece", little: false, place: "fridge", best_before: null, since, opened_on: null, touched_on: null, section: "dairy" });

let ai: { agreed: boolean } | null;
let reading: Reading;
let items: ShoppingItem[];
let packs: Pack[];
let calls: Call[];

const refusal = (status: number, code: string, detail: string) => () => ({ status, json: { code, detail } });
const lists = (revision: number) => ({ list: { revision, items }, pantry: { revision, items: packs, products: [], typical: [] } });
function api(extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: { authenticated: true, guest_memberships: [], profile: { id: 1, main_group_id: 1, display_name: "Ann" }, ai } }),
    "GET /health": () => ({ json: { ok: true } }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/shopping/": () => ({ json: lists(1).list }),
    "GET /groups/1/pantry/": () => ({ json: lists(1).pantry }),
    "GET /groups/1/shopping/suggestions/": () => ({ json: [] }),
    "POST /groups/1/shopping/changes/": ({ body }) => ({ json: { results: (body!.changes as { id: string }[]).map((c) => ({ id: c.id, result: "done", code: null })), ...lists(2) } }),
    "POST /ai/consent": () => {
      ai = { agreed: true };
      return { status: 204, json: null };
    },
    "DELETE /ai/consent": () => {
      ai = { agreed: false };
      return { status: 204, json: null };
    },
    "POST /groups/1/pantry/readings/": () => ({ json: reading }),
    "POST /groups/1/expenses/7/receipts/r1/read": () => ({ json: reading }),
    [`POST /groups/1/pantry/readings/${UID}/confirm`]: () => ({ json: { already: false, ...lists(3) } }),
    ...extra,
  };
}
const page = (group: GroupDetail) => (
  <Routes>
    <Route path="/g/1" element={<Outlet context={group} />}>
      <Route path="shopping" element={<ShoppingPage />} />
      <Route path="pantry" element={<PantryPage />} />
    </Route>
  </Routes>
);
async function open(extra: ApiRoutes = {}, at: "pantry" | "shopping" = "pantry", group = GROUP) {
  calls = mockApi(api(extra));
  renderWith(page(group), `/g/1/${at}`);
  await screen.findByTestId(at === "pantry" ? "pantry" : "shopping-open");
}
const photo = (type = "image/jpeg") => new File(["x"], "r", { type });
const choose = async (file = photo()) => fireEvent.change(await screen.findByLabelText("Choose a photo", { selector: "input" }), { target: { files: [file] } });
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const press = (name: string | RegExp) => fireEvent.click(button(name));
const tick = (name: string) => screen.getByRole("checkbox", { name: `${name} into the pantry` }) as HTMLInputElement;
const part = (name: string) => within(screen.getByTestId("receipt-review")).getByRole("region", { name });
const posts = (end: string) => calls.filter((c) => c.method === "POST" && c.path.endsWith(end));
const confirmed = () => posts("/confirm")[0].body as { on: string; put: Record<string, unknown>[]; finish: string[] };
const review = () => screen.findByTestId("receipt-review");

beforeEach(() => {
  setStoreForTests(new MemoryStore());
  serverAnswered();
  ai = { agreed: true };
  items = [item("m", "Milk")];
  packs = [pack("Butter", addDays(today(), -1))];
  reading = {
    uid: UID,
    already: false,
    differs: null,
    lines: [line("Milk", { amount_milli: 1_000_000, unit: "ml" }), line("Butter"), line("Eggs", { amount_milli: 6_000, unit: "piece" }), line("Basil", { sure: false }), line("Dish soap", { food: false })],
  };
});
afterEach(async () => {
  vi.useRealTimers();
  resetWidth();
  await act(async () => {
    await clearDevice();
    clearShopping();
  });
});

// ---- who has a button ----

test("without the switch of the operator there is no button anywhere", async () => {
  ai = null;
  await open();
  expect(screen.queryByTestId("read-new-receipt")).toBeNull();
});

const stored = (kinds: string[], group: GroupDetail) => {
  const receipts = kinds.map((kind, n) => ({ id: `r${n + 1}`, kind, bytes: 1, width: 1, height: 1, created_at: "" }));
  calls = mockApi(api());
  renderWith(<StoredReceipts groupId={1} group={group} row={row({ id: 7, receipts } as Partial<ExpenseRow>) as ExpenseRow} />);
};
test("a stored photo has the button, a PDF and a group without a pantry do not", async () => {
  stored(["photo", "pdf"], GROUP);
  expect(await screen.findAllByRole("button", { name: /to pantry$/ })).toHaveLength(1);
});
test.each([
  ["a PDF", ["pdf"], GROUP],
  ["no pantry", ["photo"], makeGroup({ pantry_on: false })],
])("no button: %s", async (_, kinds, group) => {
  stored(kinds, group);
  await waitFor(() => expect(calls.some((c) => c.path === "/me")).toBe(true));
  await act(async () => undefined);
  expect(screen.queryByRole("button", { name: /to pantry$/ })).toBeNull();
});

// ---- agreeing ----

test("nothing is sent before somebody agrees, and the question comes once", async () => {
  ai = { agreed: false };
  await open();
  await choose();
  const words = await screen.findByTestId("ai-consent");
  for (const part of ["Anthropic", "loyalty card", "names in the group", "within 30 days"]) expect(words).toHaveTextContent(part);
  expect(posts("/readings/")).toHaveLength(0);
  press("I agree, read this receipt");
  await review();
  expect(posts("/ai/consent")[0].body).toEqual({ version: 1 });
  expect(posts("/readings/")).toHaveLength(1);
  press("Close");
  await choose();
  await review();
  expect(posts("/ai/consent")).toHaveLength(1);
});

test("not now sends nothing", async () => {
  ai = { agreed: false };
  await open();
  await choose();
  await screen.findByTestId("ai-consent");
  press("Not now");
  expect(screen.queryByTestId("read-receipt")).toBeNull();
  expect(calls.filter((c) => c.method === "POST")).toEqual([]);
});

test("the account page says it, and it can be taken back", async () => {
  calls = mockApi(api());
  renderWith(<AiConsent />);
  expect(await screen.findByText("You agreed to this.")).toBeVisible();
  press("Take it back");
  expect(await screen.findByText(/You have not agreed/)).toBeVisible();
});

test("words that changed since are asked again", async () => {
  await open({ "POST /groups/1/pantry/readings/": refusal(409, "ai_consent_needed", "Read and agree first") });
  await choose();
  expect(await screen.findByTestId("ai-consent")).toBeVisible();
});

// ---- checking ----

test("the lines stand in their groups with the printed text, and the unsure ones are marked", async () => {
  await open();
  await choose();
  await review();
  expect(screen.getByTestId("receipt-count")).toHaveTextContent("4 products, 1 to check");
  expect(within(part("On your list")).getByText("MILK X")).toBeVisible();
  expect(within(part("Already at home")).getByText(/^came in /)).toBeVisible();
  expect(within(part("New")).getAllByTestId("receipt-line")).toHaveLength(2);
  expect(within(part("Not for the pantry")).getByText("Dish soap")).toBeVisible();
  expect(screen.getAllByTestId("please-check")).toHaveLength(1);
  expect([tick("Milk"), tick("Butter"), tick("Eggs"), tick("Basil")].map((t) => t.checked)).toEqual([true, false, true, true]);
  expect(posts("/confirm")).toHaveLength(0);
});

test("what is added is what the screen shows", async () => {
  await open();
  await choose();
  await review();
  press("Correct Basil");
  fireEvent.change(screen.getByLabelText("Product"), { target: { value: "Thai basil" } });
  fireEvent.click(button("Fridge"));
  press("Correct Thai basil"); // closes it
  expect(screen.queryByTestId("please-check")).toBeNull();
  fireEvent.click(tick("Eggs"));
  press("Add 2 products");
  expect(await screen.findByText("2 products added to the pantry.")).toBeVisible();
  const { on, put, finish } = confirmed();
  expect({ on, finish }).toEqual({ on: today(), finish: [] });
  expect(put).toEqual([
    { item: expect.any(String), items: ["m"], name: "Milk", amount_milli: 1_000_000, unit: "ml", best_before: null, line: 0 },
    { item: expect.any(String), items: [], name: "Thai basil", amount_milli: null, unit: "", best_before: null, place: "fridge", line: 3 },
  ]);
});

test("a name typed in an open line counts, and the cursor stays while typing", async () => {
  items = [item("m", "Milk"), item("o", "Oat drink")];
  await open();
  await choose();
  await review();
  press("Correct Eggs");
  const field = screen.getByLabelText("Product");
  field.focus();
  fireEvent.change(field, { target: { value: "Oat drink" } });
  expect(document.activeElement).toBe(screen.getByLabelText("Product"));
  press("Add 3 products");
  await screen.findByText("3 products added to the pantry.");
  expect(confirmed().put.find((p) => p.name === "Oat drink")).toMatchObject({ items: ["o"], line: 2 });
});

test("it is food, said here, is sent with the line", async () => {
  await open();
  await choose();
  await review();
  press("Dish soap: it is food");
  await waitFor(() => expect(tick("Dish soap").checked).toBe(true));
  press("Add 4 products");
  await screen.findByText("4 products added to the pantry.");
  expect(confirmed().put.find((p) => p.name === "Dish soap")).toMatchObject({ food: true, line: 4 });
});

test("text from the receipt is shown as text", async () => {
  reading.lines = [line("<b>Milk</b>", { printed: "<img src=x onerror=alert(1)>" })];
  await open();
  await choose();
  const shown = await review();
  expect(shown).toHaveTextContent("<b>Milk</b>");
  expect(shown.querySelector("img, b")).toBeNull();
});

test("the total that differs is said", async () => {
  reading.differs = { receipt_cents: 2345, expense_cents: 125000, currency: "EUR", receipts: 2 };
  stored(["photo"], GROUP);
  fireEvent.click(await screen.findByRole("button", { name: "Add to pantry" }));
  expect(await screen.findByTestId("receipt-differs")).toHaveTextContent("The receipt says 23.45 EUR, the expense 1,250.00 EUR. Nothing was changed. It has 2 receipts.");
});

test("closing with corrections asks, and without none", async () => {
  await open();
  await choose();
  await review();
  press("Close");
  expect(screen.queryByTestId("read-receipt")).toBeNull();
  await choose();
  await review();
  fireEvent.click(tick("Eggs"));
  press("Close");
  const ask = screen.getByRole("alertdialog");
  expect(ask).toHaveTextContent("What you changed here is lost");
  fireEvent.click(within(ask).getByRole("button", { name: "Stay" }));
  expect(tick("Eggs").checked).toBe(false);
});

// ---- already there, trouble, offline ----

test("a receipt that is in the pantry already adds nothing", async () => {
  reading = { ...reading, already: true, lines: [] };
  await open();
  await choose();
  expect(await screen.findByTestId("reading-added")).toHaveTextContent("in the pantry already. Nothing was added.");
});

test("the other phone was faster", async () => {
  await open({ [`POST /groups/1/pantry/readings/${UID}/confirm`]: () => ({ json: { already: true, ...lists(3) } }) });
  await choose();
  await review();
  press("Add 3 products");
  expect(await screen.findByTestId("reading-added")).toHaveTextContent("in the pantry already");
});

test("a photo that is being read is asked for again", async () => {
  let n = 0;
  await open({ "POST /groups/1/pantry/readings/": () => (++n < 3 ? { status: 409, json: { code: "reading_running", detail: "x" } } : { json: reading }) });
  vi.useFakeTimers({ shouldAdvanceTime: true });
  await choose();
  await screen.findByTestId("reading");
  for (let i = 0; i < 2; i++) await act(async () => void (await vi.advanceTimersByTimeAsync(3_000)));
  await review();
  expect(n).toBe(3);
});

test.each([
  [503, "ai_busy", "Claude has too much to do.", true],
  [504, "ai_timeout", "Reading took too long.", true],
  [502, "ai_answer_unusable", "The receipt could not be read.", true],
  [429, "ai_month_limit", "This server has used its money. It works again on 1 February.", false],
  [429, "ai_day_limit", "You have read 20 receipts today.", false],
])("%i %s is said, and can be tried again when that helps", async (status, code, detail, again) => {
  let fail = true;
  await open({ "POST /groups/1/pantry/readings/": () => (fail ? { status, json: { code, detail: `${code}: ${detail}` } } : { json: reading }) });
  await choose();
  expect(await screen.findByTestId("reading-failed")).toHaveTextContent(detail);
  expect(screen.getByTestId("reading-failed")).not.toHaveTextContent(code);
  expect(screen.queryByRole("button", { name: "Try again" }) !== null).toBe(again);
  if (!again) return;
  fail = false;
  press("Try again");
  await review();
});

test("a PDF is not sent", async () => {
  await open();
  await choose(photo("application/pdf"));
  expect(await screen.findByTestId("reading-failed")).toHaveTextContent("Only a photo can be read, not a PDF.");
  expect(posts("/readings/")).toHaveLength(0);
});

test("a failed adding keeps the screen and can be sent again", async () => {
  let fail = true;
  await open({ [`POST /groups/1/pantry/readings/${UID}/confirm`]: () => (fail ? { status: 400, json: { code: "pantry_full", detail: "pantry_full: The pantry is full." } } : { json: { already: false, ...lists(3) } }) });
  await choose();
  await review();
  press("Add 3 products");
  expect(await screen.findByText("The pantry is full.")).toBeVisible();
  fail = false;
  press("Add 3 products");
  await screen.findByText("3 products added to the pantry.");
  const [first, second] = posts("/confirm").map((c) => c.body);
  expect(second).toEqual(first);
});

test("without a connection the button is off and says why", async () => {
  await open();
  await screen.findByTestId("read-new-receipt");
  act(() => noAnswer());
  expect(screen.getByTestId("read-new-receipt")).toHaveTextContent("This needs internet.");
  expect(button("Choose a photo")).toBeDisabled();
});

// ---- at the end of a shopping ----

test.each([390, 1440])("finish shopping with a receipt ends the whole shopping, at %i px", async (width) => {
  setWidth(width);
  items = [item("m", "Milk"), item("s", "Salt"), item("w", "Washing powder", { food: false })];
  packs = [];
  await open({}, "shopping");
  press("Finish shopping");
  const input = await screen.findByLabelText(width < 1024 ? "Choose a photo" : "Read a receipt", { selector: "input" });
  fireEvent.change(input, { target: { files: [photo()] } });
  await review();
  expect(within(part("Ticked, but not on the receipt")).getByText("Salt")).toBeVisible();
  expect(within(part("Not for the pantry")).getByText("Washing powder")).toBeVisible();
  press("Add 5 products and finish");
  await screen.findByText("5 products added to the pantry.");
  const { put, finish } = confirmed();
  expect(put.map((p) => [p.name, p.items])).toEqual([
    ["Milk", ["m"]],
    ["Butter", []],
    ["Eggs", []],
    ["Basil", []],
    ["Salt", ["s"]],
  ]);
  expect(finish).toEqual(["w"]);
  press("Done");
  await waitFor(() => expect(screen.queryByText("Finish shopping", { selector: "h2" })).toBeNull());
});
