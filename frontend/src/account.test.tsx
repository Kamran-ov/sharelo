import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { CHANGE_INVALID_TEXT, deleteSummary, passwordMismatch, setLoginNotice } from "./lib/account";
import Account from "./pages/Account";
import ConfirmEmail from "./pages/ConfirmEmail";
import Login from "./pages/Login";

afterEach(() => vi.unstubAllGlobals());

const PROFILE = {
  id: 1,
  display_name: "Ann",
  email: "ann@example.com",
  main_group_id: 1,
  email_verified: true,
  has_password: true,
  google_linked: false,
};

const ME = {
  authenticated: true,
  profile: PROFILE,
  guest_memberships: [],
  guest_refused: [],
  google_enabled: false,
  registration_open: false,
  can_register: false,
  email_enabled: true,
  push_public_key: null,
  version: { commit: null, deployed_at: null },
};

const SIGNED_OUT = { ...ME, authenticated: false, profile: null };

const PREVIEW = { solo_groups: [{ id: 7, name: "Diary", expense_count: 3 }], shared_group_count: 2 };

type Reply = { status: number; body: unknown };

function mockApi(replies: Record<string, Reply[]>, initialMe: object = ME, meDelayMs = 0) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  let me = initialMe;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init?.method ?? "GET";
      if (path === "/me") {
        // The body is what the server said when asked; a slow answer lands later.
        const body = JSON.stringify(me);
        if (meDelayMs) await new Promise((r) => setTimeout(r, meDelayMs));
        return new Response(body, { status: 200 });
      }
      // 051: the Main group card reads the groups list; a read, not one of the writes asserted here.
      if (method === "GET" && path === "/groups/") return new Response(JSON.stringify([]), { status: 200 });
      // 064: the own names list, likewise a read.
      if (method === "GET" && path === "/account/own-names/") return new Response(JSON.stringify([]), { status: 200 });
      // 083: my payment details, likewise a read.
      if (method === "GET" && path === "/account/payment-details") return new Response(JSON.stringify({ revolut: "", wise: "", paypal: "", iban: "", iban_holder: "" }), { status: 200 });
      calls.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const next = replies[`${method} ${path}`]?.shift() ?? { status: 200, body: {} };
      // Like the server: once the account is gone, /api/me answers signed out.
      if (method === "POST" && path === "/account/delete" && next.status === 200) me = SIGNED_OUT;
      return new Response(JSON.stringify(next.body), { status: next.status });
    }),
  );
  return calls;
}

function renderAt(path: string, routes: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          {routes}
          <Route path="/groups" element={<p>groups page</p>} />
          <Route path="/forgot" element={<p>forgot page</p>} />
          <Route path="/login" element={<Login />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

const accountRoute = <Route path="/account" element={<Account />} />;

test("mismatched_new_passwords_send_nothing", async () => {
  const calls = mockApi({});
  renderAt("/account", accountRoute);
  fireEvent.click(await screen.findByTestId("change-password"));
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "old-password-1" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "violet-anchor-42" } });
  fireEvent.change(screen.getByLabelText("New password again"), { target: { value: "violet-anchor-43" } });
  expect(screen.getByText("The new passwords don't match.")).toBeInTheDocument();
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Change password" }));
  expect(calls).toEqual([]);
});

test("matching_new_passwords_send_current_and_new_once", async () => {
  const calls = mockApi({ "POST /account/password": [{ status: 200, body: {} }] });
  renderAt("/account", accountRoute);
  fireEvent.click(await screen.findByTestId("change-password"));
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "old-password-1" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "violet-anchor-42" } });
  fireEvent.change(screen.getByLabelText("New password again"), { target: { value: "violet-anchor-42" } });
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Change password" }));
  expect(await screen.findByTestId("password-changed")).toBeInTheDocument();
  expect(calls).toEqual([
    { method: "POST", path: "/account/password", body: { current_password: "old-password-1", new_password: "violet-anchor-42" } },
  ]);
});

test("wrong_current_password_is_shown_next_to_the_button", async () => {
  mockApi({ "POST /account/password": [{ status: 400, body: { code: "wrong_password", detail: "That is not your current password." } }] });
  renderAt("/account", accountRoute);
  fireEvent.click(await screen.findByTestId("change-password"));
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "x" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "violet-anchor-42" } });
  fireEvent.change(screen.getByLabelText("New password again"), { target: { value: "violet-anchor-42" } });
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Change password" }));
  expect(await screen.findByText("That is not your current password.")).toBeInTheDocument();
});

test("change_email_sends_new_address_and_password_and_says_check_the_new_inbox", async () => {
  const calls = mockApi({ "POST /account/email": [{ status: 200, body: {} }] });
  renderAt("/account", accountRoute);
  fireEvent.click(await screen.findByTestId("change-email"));
  fireEvent.change(screen.getByLabelText("New email"), { target: { value: "ann.new@example.com" } });
  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "pw-123456789" } });
  fireEvent.click(screen.getByRole("button", { name: "Send confirmation link" }));
  expect(await screen.findByTestId("email-sent")).toHaveTextContent("ann.new@example.com");
  expect(calls).toEqual([{ method: "POST", path: "/account/email", body: { new_email: "ann.new@example.com", password: "pw-123456789" } }]);
});

test("google_only_rows_show_the_explanations_instead_of_buttons", async () => {
  mockApi({}, { ...ME, profile: { ...PROFILE, has_password: false, google_linked: true } });
  renderAt("/account", accountRoute);
  expect(await screen.findByText(/its email follows your Google account/)).toBeInTheDocument();
  expect(screen.queryByTestId("change-email")).not.toBeInTheDocument();
  expect(screen.queryByTestId("change-password")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Forgot password" })).toBeInTheDocument();
});

test("delete_preview_lists_solo_groups_and_the_button_waits_for_the_word", async () => {
  const calls = mockApi({ "GET /account/delete": [{ status: 200, body: PREVIEW }] });
  renderAt("/account", accountRoute);
  fireEvent.click(await screen.findByTestId("delete-account"));
  const summary = await screen.findByTestId("delete-summary");
  expect(summary).toHaveTextContent("Diary (just you): deleted with its 3 expenses");
  expect(summary).toHaveTextContent("You stay in 2 shared groups as a former member");
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "pw-123456789" } });
  const button = screen.getByTestId("delete-confirm");
  expect(button).toBeDisabled();
  fireEvent.change(screen.getByLabelText('Type "delete" to confirm'), { target: { value: "delet" } });
  expect(button).toBeDisabled();
  fireEvent.change(screen.getByLabelText('Type "delete" to confirm'), { target: { value: "Delete" } });
  expect(button).toBeEnabled();
  expect(calls.filter((c) => c.method === "POST")).toEqual([]);
});

test("confirmed_delete_sends_the_shown_solo_ids_and_lands_on_login_with_a_notice", async () => {
  const calls = mockApi(
    { "GET /account/delete": [{ status: 200, body: PREVIEW }], "POST /account/delete": [{ status: 200, body: SIGNED_OUT }] },
  );
  renderAt("/account", accountRoute);
  fireEvent.click(await screen.findByTestId("delete-account"));
  await screen.findByTestId("delete-summary");
  fireEvent.change(screen.getByLabelText('Type "delete" to confirm'), { target: { value: "delete" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "pw-123456789" } });
  fireEvent.click(screen.getByTestId("delete-confirm"));
  expect(await screen.findByTestId("login-notice")).toHaveTextContent("Your account was deleted.");
  expect(calls.find((c) => c.method === "POST")).toEqual({
    method: "POST",
    path: "/account/delete",
    body: { confirm: "delete", password: "pw-123456789", solo_group_ids: [7] },
  });
});

test("confirm_email_page_shows_the_new_address", async () => {
  const calls = mockApi({ "POST /auth/email-change/confirm": [{ status: 200, body: { email: "ann.new@example.com" } }] }, SIGNED_OUT);
  renderAt("/confirm-email/tok-1", <Route path="/confirm-email/:token" element={<ConfirmEmail />} />);
  expect(await screen.findByTestId("new-email")).toHaveTextContent("ann.new@example.com");
  expect(calls).toEqual([{ method: "POST", path: "/auth/email-change/confirm", body: { token: "tok-1" } }]);
});

test("confirm_email_page_shows_the_invalid_link_text", async () => {
  mockApi({ "POST /auth/email-change/confirm": [{ status: 400, body: { code: "email_change_link_invalid", detail: "x" } }] }, SIGNED_OUT);
  renderAt("/confirm-email/tok-1", <Route path="/confirm-email/:token" element={<ConfirmEmail />} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(CHANGE_INVALID_TEXT);
});

test("password_mismatch_only_once_the_second_field_is_typed", () => {
  expect(passwordMismatch("abc", "")).toBe(false);
  expect(passwordMismatch("abc", "abd")).toBe(true);
  expect(passwordMismatch("abc", "abc")).toBe(false);
});

test("delete_summary_singular_and_no_shared_line_when_none", () => {
  expect(deleteSummary({ solo_groups: [{ id: 1, name: "A", expense_count: 1 }], shared_group_count: 0 })).toEqual([
    "A (just you): deleted with its 1 expense",
  ]);
});

test("a_me_fetch_in_flight_during_delete_does_not_sign_the_page_back_in", async () => {
  mockApi(
    { "GET /account/delete": [{ status: 200, body: PREVIEW }], "POST /account/delete": [{ status: 200, body: SIGNED_OUT }] },
    ME,
    150,
  );
  const client = renderAt("/account", accountRoute);
  fireEvent.click(await screen.findByTestId("delete-account"));
  await screen.findByTestId("delete-summary");
  fireEvent.change(screen.getByLabelText('Type "delete" to confirm'), { target: { value: "delete" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "pw-123456789" } });
  // Asked before the delete: answers "signed in", but only after the delete has returned.
  void client.refetchQueries({ queryKey: ["me"] });
  fireEvent.click(screen.getByTestId("delete-confirm"));
  expect(await screen.findByTestId("login-notice")).toHaveTextContent("Your account was deleted.");
  await new Promise((r) => setTimeout(r, 300));
  expect(screen.queryByText("groups page")).not.toBeInTheDocument();
});

test("account_page_without_a_profile_goes_to_sign_in_not_groups", async () => {
  // The state the page is in right after a delete: if it redirected to /groups it would race the
  // sheet's own navigation to /login.
  setLoginNotice("Your account was deleted.");
  mockApi({}, SIGNED_OUT);
  renderAt("/account", accountRoute);
  expect(await screen.findByTestId("login-notice")).toHaveTextContent("Your account was deleted.");
  expect(screen.queryByText("groups page")).not.toBeInTheDocument();
});
