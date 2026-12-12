import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import { resetWidth, setWidth } from "../desktop/testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes as ApiRoutes } from "../desktop/testkit";
import { MERGED_PAYMENT, mergedRow, reviewBody } from "../lib/bankPaymentFixture";
import BankImport from "./BankImport";

// Ticket 061 on the phone: a payment paid from two balances is one card; the last upload's
// skipped identical line is read from the list, so it is there after a reload too.

function renderPhone(body = reviewBody([mergedRow()]), extra: ApiRoutes = {}): Call[] {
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
