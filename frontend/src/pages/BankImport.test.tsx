import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import { resetWidth, setWidth } from "../desktop/testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes as ApiRoutes } from "../desktop/testkit";
import { MERGED_PAYMENT, mergedRow, reviewBody } from "../lib/bankPaymentFixture";
import BankImport from "./BankImport";

// Ticket 061 on the phone: a payment paid from two balances is one card; the last upload's
// skipped identical line is read from the list, so it is there after a reload too.

function renderPhone(body: unknown = reviewBody([mergedRow()]), extra: ApiRoutes = {}): Call[] {
  setWidth(390);
  const calls = mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/bank-rows/": () => ({ json: body }),
    ...extra,
  });
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={makeGroup()} />}>
        <Route path="bank-import" element={<BankImport />} />
      </Route>
    </Routes>,
    "/g/1/bank-import",
  );
  return calls;
}

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

test("shows the identical line skipped from last_upload", async () => {
  renderPhone();
  expect(await screen.findByTestId("last-upload")).toHaveTextContent("Last upload: 1 identical line skipped");
});

test("no notice when the last upload skipped nothing of the kind", async () => {
  renderPhone(reviewBody([mergedRow()], { batch: 4, label: "x.csv", uploaded_at: "2026-12-12T09:00:00Z", skipped: { money_in: 2 }, joined_earlier: 0 }));
  await screen.findAllByTestId("bank-row");
  expect(screen.queryByTestId("last-upload")).toBeNull();
});

test("merged payment is one card, collapsed then expanded, with the shop total", async () => {
  renderPhone();
  const cards = await screen.findAllByTestId("bank-row");
  expect(cards).toHaveLength(1);
  const card = cards[0];
  expect(within(card).getByTestId("row-amount")).toHaveTextContent("660,000.00 VND= 21.46 EUR");
  expect(within(card).getByTestId("payment-merged")).toHaveTextContent("Paid from 2 balances");
  expect(within(card).queryByTestId("payment-parts")).toBeNull();
  const toggle = within(card).getByTestId("payment-toggle");
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  const parts = within(card).getByTestId("payment-parts");
  expect(parts).toHaveTextContent("Part 122,571.00 VND");
  expect(parts).toHaveTextContent("Part 220.71 EUR");
});

test("Split calls the split route for the payment's row", async () => {
  const calls = renderPhone(reviewBody([mergedRow()]), { "POST /groups/1/bank-rows/7/split": () => ({ json: [] }) });
  const card = (await screen.findAllByTestId("bank-row"))[0];
  fireEvent.click(within(card).getByTestId("payment-toggle"));
  fireEvent.click(within(card).getByRole("button", { name: "Split into 2 rows" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/groups/1/bank-rows/7/split")).toBe(true));
});

test("a part shown on its own reads part 1/2 and offers Merge back", async () => {
  const alone = { ...MERGED_PAYMENT, merged: false, parts: [], amount_cents: null, original_amount_cents: null, original_currency: null };
  const calls = renderPhone(reviewBody([mergedRow({ payment: alone })]), { "POST /groups/1/bank-rows/7/merge": () => ({ json: [] }) });
  const card = (await screen.findAllByTestId("bank-row"))[0];
  expect(within(card).getByTestId("payment-part")).toHaveTextContent("part 1/2");
  expect(within(card).getByTestId("row-amount")).toHaveTextContent("22,571.00 VND");
  fireEvent.click(within(card).getByTestId("payment-merge"));
  await waitFor(() => expect(calls.some((c) => c.path === "/groups/1/bank-rows/7/merge")).toBe(true));
});

// ---- 062: Include on the phone cards, the review Menu and "Import N as shown" ----

const ruleSuggestion = { category: 12, category_name: "Groceries", decision: "shared", preset: "equal", params: {}, basis: "rule", rule: 3, description: "Esselunga", times_used: 0 };
const recordedFlag = { expense: 55, description: "Esselunga", date: "2026-11-12", amount_cents: 1000, currency: "EUR" };

function card(id: number, over: Record<string, unknown> = {}) {
  return {
    id,
    date: `2026-11-${String(10 + id).padStart(2, "0")}`,
    amount_cents: 1000 * id,
    currency: "EUR",
    description: `SHOP ${id}`,
    merchant: `SHOP ${id}`,
    source: "bank",
    direction: "out",
    hints: [],
    status: "pending",
    suggestion: { ...ruleSuggestion, description: `Shop ${id}` },
    possibly_recorded: null,
    possibly_reimported: null,
    bulk_eligible: true,
    result: null,
    payment: null,
    ...over,
  };
}

function cardsBody(rows: ReturnType<typeof card>[], over: Record<string, unknown> = {}) {
  const eligible = rows.filter((r) => r.bulk_eligible);
  return {
    rows,
    counts: { to_review: rows.length, suggested: eligible.length, possibly_added: 0, done: 0, skipped: 0 },
    bulk: { count: eligible.length, totals: eligible.length ? [{ currency: "EUR", cents: eligible.reduce((s, r) => s + r.amount_cents, 0) }] : [] },
    category_splits: { "11": { preset: "full_for_other", params: { other: 2 } }, "12": { preset: "equal", params: {} }, "21": { preset: "equal", params: {} } },
    last_upload: null,
    ...over,
  };
}

const CHOSEN_OK = { created: [], refused: [], skipped: [], totals: [] };
const cardOf = (shop: string) => screen.getAllByTestId("bank-row").find((c) => c.textContent?.includes(shop))!;
const tick = (shop: string) => within(cardOf(shop)).getByRole("checkbox", { name: `Include ${shop}` }) as HTMLInputElement;
const menu = (item: string) => {
  fireEvent.click(screen.getByTestId("review-menu"));
  fireEvent.click(screen.getByRole("menuitem", { name: item }));
};
const posted = (calls: Call[]) => calls.find((c) => c.method === "POST" && c.path.endsWith("/resolve-chosen"))!.body as { items: Record<string, unknown>[] };

test("test_phone_menu_exclude_all_shown_then_import_sends_only_ticked_rows", async () => {
  const calls = renderPhone(cardsBody([card(1), card(2), card(3), card(4)]), { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: CHOSEN_OK }) });
  await screen.findAllByTestId("bank-row");
  expect(screen.getByTestId("import-chosen")).toHaveTextContent("Import 4 as shown");
  menu("Exclude all shown");
  expect(screen.queryByTestId("import-chosen")).toBeNull();
  fireEvent.click(tick("SHOP 2"));
  fireEvent.click(tick("SHOP 4"));
  expect(screen.getByTestId("import-chosen")).toHaveTextContent("Import 2 as shown");
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(calls.some((c) => c.path.endsWith("/resolve-chosen"))).toBe(true));
  expect(posted(calls).items.map((i) => i.row)).toEqual([2, 4]);
  expect(posted(calls).items.every((i) => i.decision === "shared")).toBe(true);
});

test("test_phone_import_hidden_when_nothing_is_included", async () => {
  renderPhone(cardsBody([card(1, { possibly_recorded: recordedFlag, bulk_eligible: false })]));
  await screen.findAllByTestId("bank-row");
  // The only card is flagged, so it starts excluded: no Import bar.
  expect(tick("SHOP 1").checked).toBe(false);
  expect(screen.queryByTestId("import-chosen")).toBeNull();
});

test("test_phone_include_all_shown_leaves_flagged_rows_excluded", async () => {
  const calls = renderPhone(cardsBody([card(1), card(2, { possibly_recorded: recordedFlag, bulk_eligible: false })]), { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: CHOSEN_OK }) });
  await screen.findAllByTestId("bank-row");
  menu("Exclude all shown");
  menu("Include all shown");
  expect(tick("SHOP 1").checked).toBe(true);
  expect(tick("SHOP 2").checked).toBe(false);
  // Ticked by hand, the flagged row is a conscious include: sent with add_anyway.
  fireEvent.click(tick("SHOP 2"));
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(calls.some((c) => c.path.endsWith("/resolve-chosen"))).toBe(true));
  expect(posted(calls).items.find((i) => i.row === 2)).toMatchObject({ add_anyway: true });
  expect(posted(calls).items.find((i) => i.row === 1)).not.toHaveProperty("add_anyway");
});

test("test_phone_import_sends_what_the_card_shows", async () => {
  const calls = renderPhone(cardsBody([card(1)]), { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: CHOSEN_OK }) });
  await screen.findAllByTestId("bank-row");
  const c = cardOf("SHOP 1");
  fireEvent.change(within(c).getByRole("combobox", { name: "Category for SHOP 1" }), { target: { value: "11" } });
  fireEvent.change(within(c).getByRole("textbox", { name: "Description for SHOP 1" }), { target: { value: "Dinner out" } });
  fireEvent.click(within(c).getByRole("checkbox", { name: "Remember for this shop" }));
  expect(within(c).getByTestId("import-as")).toHaveTextContent("Import adds it as Shared · All the other");
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(calls.some((x) => x.path.endsWith("/resolve-chosen"))).toBe(true));
  expect(posted(calls).items).toEqual([{ row: 1, decision: "shared", category: 11, preset: "full_for_other", params: { other: 2 }, remember: true, description: "Dinner out" }]);
});

test("test_phone_menu_on_possibly_added_chip_changes_only_that_chips_rows", async () => {
  const flaggedCard = card(2, { possibly_reimported: { row: 9, description: "x", date: "2026-10-02", status: "personal", uploaded_on: "2026-10-05" }, bulk_eligible: false });
  // The flagged row is ticked by hand on To review first; the chip then holds only it.
  const all = [card(1), flaggedCard];
  renderPhone(cardsBody(all));
  await screen.findAllByTestId("bank-row");
  vi.stubGlobal("fetch", vi.fn());
  const calls = mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/bank-rows/": (c) => ({ json: cardsBody(c.path.includes("state=possibly_added") ? [flaggedCard] : all) }),
  });
  fireEvent.click(tick("SHOP 2"));
  fireEvent.click(screen.getByTestId("chip-possibly_added"));
  await waitFor(() => expect(screen.getAllByTestId("bank-row")).toHaveLength(1));
  expect(calls.some((c) => c.path.includes("state=possibly_added"))).toBe(true);
  menu("Exclude all shown");
  expect(tick("SHOP 2").checked).toBe(false);
  fireEvent.click(screen.getByTestId("chip-to_review"));
  await waitFor(() => expect(screen.getAllByTestId("bank-row")).toHaveLength(2));
  // SHOP 1 was not shown on that chip: its tick is untouched.
  expect(tick("SHOP 1").checked).toBe(true);
  expect(tick("SHOP 2").checked).toBe(false);
});

test("test_phone_include_tick_survives_refetch_after_another_card_is_decided", async () => {
  let rows = [card(1), card(2), card(3)];
  const calls = mockApi({
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/bank-rows/": () => ({ json: cardsBody(rows) }),
    "POST /groups/1/bank-rows/1/resolve": () => {
      rows = rows.filter((r) => r.id !== 1);
      return { json: {} };
    },
  });
  setWidth(390);
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={makeGroup()} />}>
        <Route path="bank-import" element={<BankImport />} />
      </Route>
    </Routes>,
    "/g/1/bank-import",
  );
  await screen.findAllByTestId("bank-row");
  fireEvent.click(tick("SHOP 3"));
  expect(tick("SHOP 3").checked).toBe(false);
  fireEvent.click(within(cardOf("SHOP 1")).getByRole("button", { name: "Personal" }));
  await waitFor(() => expect(calls.filter((c) => c.method === "GET" && c.path.startsWith("/groups/1/bank-rows/")).length).toBeGreaterThan(1));
  await waitFor(() => expect(within(cardOf("SHOP 1")).getByTestId("result-line")).toBeInTheDocument());
  expect(tick("SHOP 3").checked).toBe(false);
  expect(tick("SHOP 2").checked).toBe(true);
  // The decided card has no Include box and is not counted.
  expect(within(cardOf("SHOP 1")).queryByRole("checkbox", { name: "Include SHOP 1" })).toBeNull();
  expect(screen.getByTestId("import-chosen")).toHaveTextContent("Import 1 as shown");
});

test("test_phone_import_bar_names_what_it_adds", async () => {
  renderPhone(cardsBody([card(1), card(2)]));
  await screen.findAllByTestId("bank-row");
  const bar = screen.getByRole("region", { name: "Import ticked rows" });
  expect(within(bar).getByTestId("import-chosen")).toHaveTextContent("Import 2 as shown");
  expect(bar).toHaveTextContent("Adds each ticked row with the category, description and split on its card.");
});

test("test_phone_accept_all_suggestions_is_unchanged_beside_the_import_bar", async () => {
  const calls = renderPhone(cardsBody([card(1), card(2, { bulk_eligible: false })]), {
    "POST /groups/1/bank-rows/resolve-suggested": () => ({ json: { created: [{ row: 1, expense: 9 }], refused: [], totals: [{ currency: "EUR", cents: 1000 }] } }),
  });
  await screen.findAllByTestId("bank-row");
  // Excluding everything does not narrow "Accept all suggestions": it stays the server's bulk set.
  menu("Exclude all shown");
  fireEvent.click(screen.getByTestId("bulk-accept"));
  fireEvent.click(screen.getByRole("button", { name: "Add 1" }));
  await waitFor(() => expect(calls.some((c) => c.path.endsWith("/resolve-suggested"))).toBe(true));
  expect(calls.find((c) => c.path.endsWith("/resolve-suggested"))!.body).toEqual({ row_ids: [1] });
});

// ---- 064 on the phone ----

const phoneRow = (id: number, over: Record<string, unknown> = {}) => card(id, { shop_key: "coop", shop_text: "Coop", saved_rule: null, ...over });
const rememberBox = (shop: string) => within(cardOf(shop)).getByRole("checkbox", { name: "Remember for this shop" }) as HTMLInputElement;

test("test_phone_shows_and_imports_a_choice_drafted_elsewhere", async () => {
  const draft = { include: null, category: 11, description: "Dinner", decision: "skip", remember: null };
  const calls = renderPhone(cardsBody([phoneRow(1, { draft })]), { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: CHOSEN_OK }) });
  await screen.findAllByTestId("bank-row");
  expect(within(cardOf("SHOP 1")).getByRole("textbox")).toHaveValue("Dinner");
  expect(within(cardOf("SHOP 1")).getByTestId("import-as")).toHaveTextContent("Import skips it");
  fireEvent.click(screen.getByTestId("import-chosen"));
  await waitFor(() => expect(calls.some((c) => c.path.endsWith("/resolve-chosen"))).toBe(true));
  expect(posted(calls).items).toEqual([{ row: 1, decision: "skip" }]);
});

test("test_phone_skip_with_remember_is_always_skip", async () => {
  const calls = renderPhone(cardsBody([phoneRow(1)]), { "POST /groups/1/bank-rows/1/resolve": () => ({ json: {} }) });
  await screen.findAllByTestId("bank-row");
  fireEvent.click(rememberBox("SHOP 1"));
  expect(cardOf("SHOP 1")).toHaveTextContent("Skip = always skip ‘coop’");
  fireEvent.click(within(cardOf("SHOP 1")).getByRole("button", { name: "Skip" }));
  await waitFor(() => expect(calls.find((c) => c.path.endsWith("/1/resolve"))?.body).toEqual({ decision: "skip", remember: true }));
});

test("test_phone_conflict_sheet_keeps_one_answer", async () => {
  const personal = { include: null, category: null, description: null, decision: "personal", remember: true };
  const calls = renderPhone(cardsBody([phoneRow(1), phoneRow(2, { draft: personal })]), { "POST /groups/1/bank-rows/resolve-chosen": () => ({ json: CHOSEN_OK }) });
  await screen.findAllByTestId("bank-row");
  fireEvent.click(rememberBox("SHOP 1"));
  fireEvent.click(screen.getByTestId("import-chosen"));
  const sheet = await screen.findByRole("dialog", { name: "Which one should be remembered?" });
  fireEvent.click(within(sheet).getByRole("radio", { name: /^Shared/ }));
  fireEvent.click(within(sheet).getByRole("button", { name: "Import 2" }));
  await waitFor(() => expect(calls.some((c) => c.path.endsWith("/resolve-chosen"))).toBe(true));
  expect(posted(calls).items.map((i) => [i.row, i.remember])).toEqual([
    [1, true],
    [2, false],
  ]);
});

test("test_phone_failed_save_is_in_the_sticky_bar_even_with_nothing_ticked", async () => {
  renderPhone(cardsBody([phoneRow(1)]), { "POST /groups/1/bank-rows/drafts": () => ({ status: 500, json: { code: "server_error", detail: "The server is down" } }) });
  await screen.findAllByTestId("bank-row");
  fireEvent.click(tick("SHOP 1"));
  const bar = await screen.findByRole("region", { name: "Import ticked rows" }, { timeout: 2000 });
  await waitFor(() => expect(within(bar).getByRole("alert")).toHaveTextContent("Not saved: The server is down"), { timeout: 2000 });
  expect(within(bar).queryByTestId("import-chosen")).toBeNull();
});

test("test_phone_row_says_when_remember_will_not_take_effect", async () => {
  const longer = { match_text: "issued by coop", action: "add", category: 12, category_name: "Groceries", preset: "equal", params: {}, exact: false, same_shop: false, outranks: true };
  const personal = { include: null, category: null, description: null, decision: "personal", remember: true };
  renderPhone(cardsBody([phoneRow(1, { saved_rule: longer, draft: personal })]));
  await screen.findAllByTestId("bank-row");
  expect(screen.getByTestId("remember-change")).toHaveTextContent("The saved rule ‘issued by coop’ is longer, so it will still decide this shop");
});

test("test_phone_money_in_has_no_remember", async () => {
  renderPhone(cardsBody([phoneRow(1, { direction: "in" }), phoneRow(2)]));
  await screen.findAllByTestId("bank-row");
  expect(within(cardOf("SHOP 1")).queryByRole("checkbox", { name: "Remember for this shop" })).toBeNull();
  expect(rememberBox("SHOP 2").disabled).toBe(false);
});

test("test_phone_new_value_badge", async () => {
  renderPhone(cardsBody([phoneRow(1, { new_values: [{ column: "Tipo", value: "Prelievo" }] }), phoneRow(2)]));
  await screen.findAllByTestId("bank-row");
  expect(within(cardOf("SHOP 1")).getByTestId("new-value")).toHaveTextContent("New value: Tipo = Prelievo");
  expect(within(cardOf("SHOP 2")).queryByTestId("new-value")).toBeNull();
});
