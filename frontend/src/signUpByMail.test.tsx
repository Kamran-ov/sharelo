// Ticket 075: with email on, creating an account asks for name and email and continues in the inbox.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

import AuthForm, { EMAIL_DISABLED_TEXT, REGISTRATION_CLOSED_TEXT, SIGN_UP_BY_MAIL_TEXT, TOO_MANY_SIGN_UPS_TEXT } from "./components/AuthForm";
import AccountSheet from "./pages/AccountSheet";
import FinishSignUp, { SIGN_UP_LINK_INVALID_TEXT, SIGN_UP_TAKEN_TEXT } from "./pages/FinishSignUp";
import Login from "./pages/Login";

afterEach(() => vi.unstubAllGlobals());

const ME = {
  authenticated: false,
  profile: null,
  guest_memberships: [] as number[],
  guest_refused: [],
  google_enabled: false,
  registration_open: true,
  can_register: true,
  email_enabled: true,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: { commit: null, deployed_at: null },
};
const SIGNED_IN = { ...ME, authenticated: true, profile: { id: 5, display_name: "Nina", email: "new@example.com", main_group_id: null } };

type Reply = { status: number; body: unknown };
const refuse = (status: number, code: string): Reply => ({ status, body: { code, detail: `${code}: x` } });

/** GET /me answers `me` as it is at that moment; every other call takes the next reply. */
function mockApi(replies: Reply[], me: { now: object } = { now: ME }) {
  document.cookie = "csrftoken=tok";
  const calls: { path: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/me") return new Response(JSON.stringify(me.now), { status: 200 });
      calls.push({ path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const next = replies.shift() ?? { status: 200, body: {} };
      return new Response(JSON.stringify(next.body), { status: next.status });
    }),
  );
  return calls;
}

const Where = () => <p data-testid="where">{useLocation().pathname}</p>;

function renderAt(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/sheet" element={<AccountSheet googleEnabled={false} canRegister emailEnabled onClose={() => {}} />} />
          <Route path="/off" element={<AuthForm googleEnabled={false} canRegister emailEnabled={false} startCreating onSignedIn={() => {}} />} />
          <Route path="/sign-up/:token" element={<FinishSignUp />} />
          <Route path="*" element={null} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

async function askFromLogin() {
  renderAt("/login");
  fireEvent.click(await screen.findByRole("button", { name: "Create account" }));
  type("Your name", "Nina");
  type("Email", "new@example.com");
}

test("with_email_the_form_asks_no_password_and_says_check_your_inbox", async () => {
  const calls = mockApi([{ status: 200, body: {} }]);
  await askFromLogin();
  expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  press("Continue");
  expect(await screen.findByRole("heading", { name: "Check your inbox" })).toBeInTheDocument();
  expect(screen.getByText("new@example.com")).toBeInTheDocument();
  expect(calls).toEqual([{ path: "/auth/sign-up", body: { email: "new@example.com", display_name: "Nina" } }]);
});

test("without_email_the_form_is_as_before", async () => {
  const calls = mockApi([{ status: 201, body: SIGNED_IN }], { now: { ...ME, email_enabled: false } });
  renderAt("/off");
  type("Your name", "Nina");
  type("Email", "new@example.com");
  type("Password", "correct-horse-battery-9");
  fireEvent.click(screen.getAllByRole("button", { name: "Create account" })[0]);
  await waitFor(() =>
    expect(calls).toEqual([
      { path: "/auth/register", body: { email: "new@example.com", password: "correct-horse-battery-9", display_name: "Nina" } },
    ]),
  );
});

test("signing_in_still_asks_for_the_password", async () => {
  mockApi([]);
  renderAt("/login");
  await screen.findByRole("button", { name: "Create account" });
  expect(screen.getByLabelText("Password")).toBeInTheDocument();
});

test("send_again_asks_once_more_and_a_refusal_stays_on_the_inbox_page", async () => {
  const calls = mockApi([{ status: 200, body: {} }, { status: 200, body: {} }, refuse(429, "throttled")]);
  await askFromLogin();
  press("Continue");
  await screen.findByRole("heading", { name: "Check your inbox" });
  press("Send again");
  await waitFor(() => expect(calls).toHaveLength(2));
  expect(calls[1]).toEqual(calls[0]);
  await waitFor(() => expect(screen.getByRole("button", { name: "Send again" })).toBeEnabled());
  press("Send again");
  expect(await screen.findByRole("alert")).toHaveTextContent(TOO_MANY_SIGN_UPS_TEXT);
  expect(screen.getByRole("heading", { name: "Check your inbox" })).toBeInTheDocument();
});

test("use_another_address_goes_back_to_the_form_with_what_was_typed", async () => {
  mockApi([{ status: 200, body: {} }]);
  await askFromLogin();
  press("Continue");
  await screen.findByRole("heading", { name: "Check your inbox" });
  press("Use another address");
  expect(screen.getByLabelText("Your name")).toHaveValue("Nina");
  expect(screen.getByLabelText("Email")).toHaveValue("new@example.com");
});

test("an_old_page_switches_to_the_mail_way_when_the_server_says_so", async () => {
  const me = { now: { ...ME, email_enabled: false } };
  mockApi([refuse(400, "sign_up_by_mail")], me);
  await askFromLogin();
  type("Password", "correct-horse-battery-9");
  me.now = ME;
  fireEvent.click(screen.getAllByRole("button", { name: "Create account" })[0]);
  expect(await screen.findByRole("button", { name: "Continue" })).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(SIGN_UP_BY_MAIL_TEXT);
  expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
  expect(screen.getByLabelText("Email")).toHaveValue("new@example.com");
});

test("the_form_asks_for_a_password_again_when_the_server_lost_its_email", async () => {
  const me = { now: ME as object };
  mockApi([refuse(503, "email_disabled")], me);
  await askFromLogin();
  me.now = { ...ME, email_enabled: false };
  press("Continue");
  expect(await screen.findByLabelText("Password")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(EMAIL_DISABLED_TEXT);
});

test("the_guest_sheet_continues_in_the_inbox_too", async () => {
  mockApi([{ status: 200, body: {} }]);
  renderAt("/sheet");
  type("Your name", "Gus");
  type("Email", "gus@example.com");
  press("Continue");
  expect(await screen.findByRole("heading", { name: "Check your inbox" })).toBeInTheDocument();
  expect(screen.getByRole("dialog", { name: "Create account" })).toBeInTheDocument();
});

async function finish(reply: Reply) {
  const calls = mockApi([reply]);
  renderAt("/sign-up/eyJ:1abc:sig");
  type("Password", "correct-horse-battery-9");
  press("Create account");
  await waitFor(() => expect(calls[0]).toEqual({ path: "/auth/sign-up/confirm", body: { token: "eyJ:1abc:sig", password: "correct-horse-battery-9" } }));
}

test.each([
  ["their group", { group_id: 7, join_token: null }, "/g/7/expenses"],
  ["the invitation", { group_id: null, join_token: "tok-1" }, "/join/tok-1"],
  ["the groups list", { group_id: null, join_token: null }, "/groups"],
])("choosing_a_password_leads_to_%s", async (_, to, url) => {
  await finish({ status: 201, body: { me: SIGNED_IN, ...to } });
  await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent(url));
});

test("opening_the_link_alone_sends_nothing", () => {
  const calls = mockApi([]);
  renderAt("/sign-up/eyJ:1abc:sig");
  expect(screen.getByRole("heading", { name: "Choose a password" })).toBeInTheDocument();
  expect(calls).toEqual([]);
});

test("an_invalid_link_offers_to_start_again", async () => {
  await finish(refuse(400, "sign_up_link_invalid"));
  expect(await screen.findByRole("heading", { name: "Link not valid" })).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(SIGN_UP_LINK_INVALID_TEXT);
  expect(screen.getByRole("link", { name: "Start again" })).toHaveAttribute("href", "/login");
});

test("a_used_link_offers_to_sign_in", async () => {
  await finish(refuse(400, "email_taken"));
  expect(await screen.findByRole("alert")).toHaveTextContent(SIGN_UP_TAKEN_TEXT);
  expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
});

test("a_weak_password_or_a_closed_server_keeps_the_field", async () => {
  await finish(refuse(400, "weak_password"));
  expect(await screen.findByRole("alert")).toHaveTextContent("weak_password: x");
  expect(screen.getByLabelText("Password")).toBeInTheDocument();
});

test("a_closed_server_says_so_on_the_password_page", async () => {
  await finish(refuse(403, "registration_closed"));
  expect(await screen.findByRole("alert")).toHaveTextContent(REGISTRATION_CLOSED_TEXT);
});
