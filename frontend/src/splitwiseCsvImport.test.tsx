// Ticket 046 (result review point 3): a CSV upload into a group that holds an API-key import
// shows the warning, keeps Import disabled until the user confirms, and then sends
// accept_other_route=true with the preview and the import.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import { ROUTER_FUTURE } from "./lib/router";
import SplitwiseImport from "./pages/SplitwiseImport";

afterEach(() => vi.unstubAllGlobals());

const ME = {
  authenticated: true,
  profile: { id: 1, display_name: "Ann", email: "a@x.it", main_group_id: 7, email_verified: true, has_password: true, google_linked: false },
  guest_memberships: [],
  guest_refused: [],
  google_enabled: false,
  registration_open: false,
  can_register: false,
  email_enabled: false,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: { commit: null, deployed_at: null },
};
const group = {
  id: 7,
  name: "Home",
  currency: "EUR",
  is_main: true,
  link_active: null,
  is_solo: false,
  share_token: "t",
  my_member_id: 70,
  members: [
    { id: 70, display_name: "Ann", profile_id: 1, is_guest: false, status: "joined" },
    { id: 71, display_name: "Bea", profile_id: 2, is_guest: false, status: "joined" },
  ],
};
const FILE = {
  rows: 2,
  date_from: "2026-01-03",
  date_to: "2026-01-04",
  currencies: ["EUR"],
  decimal: ".",
  date_format: "YYYY-MM-DD",
  date_ambiguous: false,
  people: [
    { name: "Ann", has_amounts: true, suggested_member_id: 70 },
    { name: "Bea", has_amounts: true, suggested_member_id: 71 },
  ],
};
const COUNTS = {
  expenses: 2,
  payments: 0,
  skipped: { existing: 0, zero_cost: 0, no_effect: 0, personal_skipped: 0 },
  personal: { total: 0, by_marker: 0, by_hand: 0, skipped: 0, unresolved: 0 },
  adjusted: 0,
  foreign: 0,
  unknown_categories: 0,
};
const preview = (confirmed: boolean) => ({
  file: FILE,
  mapped: true,
  counts: COUNTS,
  rows: [],
  balances: [],
  personal_rows: [],
  only_ours: [],
  deleted_here: [],
  errors: [],
  other_route_present: true,
  can_import: confirmed,
  refusal_code: confirmed ? null : "splitwise_api_import_present",
  refusal: confirmed ? null : "This group already holds this Splitwise history imported with an API key.",
});

type Call = { path: string; form: FormData | null };

function mockApi(previews: object[] = [{ ...preview(false), mapped: false }, preview(false), preview(true)]) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/me") return new Response(JSON.stringify(ME), { status: 200 });
      // 050: accounts and remembered matches; nobody to add, nothing remembered.
      if (path.startsWith("/splitwise/people/")) return new Response(JSON.stringify({ accounts: [], remembered: [] }), { status: 200 });
      calls.push({ path, form: init?.body instanceof FormData ? init.body : null });
      if (path.endsWith("/splitwise-csv/preview")) return new Response(JSON.stringify(previews.shift() ?? preview(true)), { status: 200 });
      if (path.endsWith("/splitwise-csv/import"))
        return new Response(
          JSON.stringify({ batch_id: 1, created_expenses: 2, created_payments: 0, skipped: 0, adjusted: 0, created_personal: 0, members_created: [], accounts_added: [] }),
          { status: 201 },
        );
      return new Response("[]", { status: 200 });
    }),
  );
  return calls;
}

function renderPage() {
  document.cookie = "csrftoken=tok";
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={["/g/7/splitwise-import"]}>
        <Routes>
          <Route path="/g/7" element={<Outlet context={group} />}>
            <Route path="splitwise-import" element={<SplitwiseImport />} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function toPreview() {
  const file = new File(["Date,Description\n"], "home.csv", { type: "text/csv" });
  fireEvent.change(await screen.findByTestId("splitwise-file"), { target: { files: [file] } });
  fireEvent.click(await screen.findByRole("button", { name: "Match people" }));
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
  fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
  return screen.findByTestId("splitwise-other-route");
}

test("an API-imported group shows the warning and Import stays disabled until confirmed", async () => {
  mockApi();
  renderPage();
  const warning = await toPreview();
  expect(warning).toHaveTextContent("already holds this Splitwise history imported with an API key");
  expect(warning).toHaveTextContent("counts every expense twice");
  expect(screen.getByRole("button", { name: "Import" })).toBeDisabled();
});

test("confirming sends accept_other_route=true with the preview and the import", async () => {
  const calls = mockApi();
  renderPage();
  const warning = await toPreview();
  const before = calls.filter((c) => c.path.endsWith("/preview")).at(-1);
  expect(before?.form?.get("accept_other_route")).toBeNull();
  fireEvent.click(warning.querySelector("input[type=checkbox]") as HTMLInputElement);
  await waitFor(() => expect(screen.getByRole("button", { name: "Import" })).toBeEnabled());
  expect(calls.filter((c) => c.path.endsWith("/preview")).at(-1)?.form?.get("accept_other_route")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "Import" }));
  await waitFor(() => expect(calls.some((c) => c.path.endsWith("/import"))).toBe(true));
  expect(calls.find((c) => c.path.endsWith("/import"))?.form?.get("accept_other_route")).toBe("true");
});

// ---- 049: rates no source has ----

test("a rates_missing preview asks for the rate; Check again and Import send the typed string", async () => {
  const missing = { currency: "VND", from: "2026-04-10", to: "2026-04-10", days: 1 };
  const ratesMissing = {
    ...preview(false),
    other_route_present: false,
    refusal_code: "rates_missing",
    refusal: "No exchange rate for VND on 1 day(s) between 10 Apr 2026 and 10 Apr 2026. Enter one rate for those days.",
    rates_missing: [missing],
    home_rates_missing: [],
  };
  const clean = { ...preview(true), other_route_present: false, rates_missing: [], home_rates_missing: [] };
  const calls = mockApi([{ ...preview(false), mapped: false }, ratesMissing, clean]);
  renderPage();
  const file = new File(["Date,Description\n"], "home.csv", { type: "text/csv" });
  fireEvent.change(await screen.findByTestId("splitwise-file"), { target: { files: [file] } });
  fireEvent.click(await screen.findByRole("button", { name: "Match people" }));
  fireEvent.click(await screen.findByRole("button", { name: "Next" }));
  fireEvent.click(await screen.findByRole("button", { name: "Preview" }));
  expect(await screen.findByTestId("rate-prompt")).toHaveTextContent("VND · 1 day, 10 Apr 2026");
  expect(screen.getByRole("button", { name: "Import" })).toBeDisabled();
  fireEvent.change(screen.getByTestId("rate-input-VND"), { target: { value: "30788.57" } });
  fireEvent.click(screen.getByTestId("rate-check"));
  await waitFor(() => expect(screen.getByRole("button", { name: "Import" })).toBeEnabled());
  const typed = JSON.stringify([{ currency: "VND", from: "2026-04-10", to: "2026-04-10", rate: "30788.57" }]);
  expect(calls.filter((c) => c.path.endsWith("/preview")).at(-1)?.form?.get("manual_rates")).toBe(typed);
  fireEvent.click(screen.getByRole("button", { name: "Import" }));
  await waitFor(() => expect(calls.some((c) => c.path.endsWith("/import"))).toBe(true));
  expect(calls.find((c) => c.path.endsWith("/import"))?.form?.get("manual_rates")).toBe(typed);
});
