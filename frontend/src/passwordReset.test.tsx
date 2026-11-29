import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import AuthForm from "./components/AuthForm";
import { ROUTER_FUTURE } from "./lib/router";
import ForgotPassword, { NO_EMAIL_SERVICE_TEXT, TOO_MANY_TEXT } from "./pages/ForgotPassword";
import ResetPassword, { LINK_INVALID_TEXT, MISMATCH_TEXT } from "./pages/ResetPassword";
import { VERIFY_BANNER_TEXT, VerifyEmailBanner, VerifyEmailGate } from "./pages/Settings";
import VerifyEmail, { VERIFY_INVALID_TEXT } from "./pages/VerifyEmail";

afterEach(() => vi.unstubAllGlobals());

const ME = {
  authenticated: false,
  profile: null,
  guest_memberships: [],
  guest_refused: [],
  google_enabled: false,
  registration_open: false,
  can_register: false,
  email_enabled: true,
  version: { commit: null, deployed_at: null },
};

type Reply = { status: number; body: unknown };

/** GET /api/me answers `me`; every other call gets the next reply in `replies`. */
function mockApi(replies: Reply[], me: object = ME) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/me") return new Response(JSON.stringify(me), { status: 200 });
      calls.push({ method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const next = replies.shift() ?? { status: 200, body: {} };
      return new Response(JSON.stringify(next.body), { status: next.status });
    }),
  );
  return calls;
}

function renderAt(path: string, routes: ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter future={ROUTER_FUTURE} initialEntries={[path]}>
        <Routes>
          {routes}
          <Route path="/groups" element={<p>groups page</p>} />
          <Route path="/forgot" element={<p>forgot page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const forgotRoute = <Route path="/forgot-form" element={<ForgotPassword />} />;
const resetRoute = <Route path="/reset/:uid/:token" element={<ResetPassword />} />;

async function submitForgot(email = "ann@example.com") {
  fireEvent.change(await screen.findByLabelText("Email"), { target: { value: email } });
  fireEvent.click(screen.getByRole("button", { name: "Send link" }));
}

test("forgot_password_shows_check_your_inbox_with_the_email", async () => {
  const calls = mockApi([{ status: 200, body: {} }]);
  renderAt("/forgot-form", forgotRoute);
  await submitForgot();
  expect(await screen.findByRole("heading", { name: "Check your inbox" })).toBeInTheDocument();
  expect(screen.getByText("ann@example.com")).toBeInTheDocument();
  expect(screen.queryByText(NO_EMAIL_SERVICE_TEXT)).not.toBeInTheDocument();
  expect(calls).toEqual([{ method: "POST", path: "/auth/password-reset", body: { email: "ann@example.com" } }]);
});

test("forgot_password_says_when_the_server_has_no_email_service", async () => {
  mockApi([{ status: 200, body: {} }], { ...ME, email_enabled: false });
  renderAt("/forgot-form", forgotRoute);
  await submitForgot();
  expect(await screen.findByText(NO_EMAIL_SERVICE_TEXT)).toBeInTheDocument();
});

test("forgot_password_429_reads_as_try_again_in_an_hour", async () => {
  mockApi([{ status: 429, body: { code: "throttled", detail: "x" } }]);
  renderAt("/forgot-form", forgotRoute);
  await submitForgot();
  expect(await screen.findByRole("alert")).toHaveTextContent(TOO_MANY_TEXT);
  expect(screen.queryByRole("heading", { name: "Check your inbox" })).not.toBeInTheDocument();
});

function fillReset(a: string, b: string) {
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: a } });
  fireEvent.change(screen.getByLabelText("New password again"), { target: { value: b } });
  fireEvent.click(screen.getByRole("button", { name: "Save and sign in" }));
}

test("reset_mismatch_blocks_submit", async () => {
  const calls = mockApi([]);
  renderAt("/reset/MQ/tok-1", resetRoute);
  fillReset("violet-anchor-meadow-42", "violet-anchor-meadow-43");
  expect(await screen.findByRole("alert")).toHaveTextContent(MISMATCH_TEXT);
  expect(calls).toEqual([]);
});

test("reset_success_sends_uid_token_and_navigates_to_groups", async () => {
  const calls = mockApi([{ status: 200, body: { ...ME, authenticated: true } }]);
  renderAt("/reset/MQ/tok-1", resetRoute);
  fillReset("violet-anchor-meadow-42", "violet-anchor-meadow-42");
  expect(await screen.findByText("groups page")).toBeInTheDocument();
  expect(calls[0]).toEqual({
    method: "POST",
    path: "/auth/password-reset/confirm",
    body: { uid: "MQ", token: "tok-1", new_password: "violet-anchor-meadow-42" },
  });
});

test("reset_link_invalid_offers_a_new_link", async () => {
  mockApi([{ status: 400, body: { code: "reset_link_invalid", detail: "x" } }]);
  renderAt("/reset/MQ/tok-1", resetRoute);
  fillReset("violet-anchor-meadow-42", "violet-anchor-meadow-42");
  expect(await screen.findByRole("alert")).toHaveTextContent(LINK_INVALID_TEXT);
  fireEvent.click(screen.getByRole("link", { name: "Send a new link" }));
  expect(await screen.findByText("forgot page")).toBeInTheDocument();
});

test("reset_weak_password_shows_the_server_detail", async () => {
  mockApi([{ status: 400, body: { code: "weak_password", detail: "This password is too common." } }]);
  renderAt("/reset/MQ/tok-1", resetRoute);
  fillReset("password1", "password1");
  expect(await screen.findByRole("alert")).toHaveTextContent("This password is too common.");
  expect(screen.getByLabelText("New password")).toBeInTheDocument();
});

const verifyRoute = <Route path="/verify/:token" element={<VerifyEmail />} />;

test("verify_page_confirms_the_token", async () => {
  const calls = mockApi([{ status: 200, body: { email_verified: true, has_password: true, google_linked: false } }, { status: 200, body: { email_verified: true } }]);
  renderAt("/verify/signed:abc", verifyRoute);
  expect(await screen.findByRole("heading", { name: "Email verified" })).toBeInTheDocument();
  expect(calls[0]).toEqual({ method: "POST", path: "/auth/verify-email/confirm", body: { token: "signed:abc" } });
});

test("verify_page_invalid_link_says_send_a_new_one", async () => {
  mockApi([
    { status: 400, body: { code: "verify_link_invalid", detail: "x" } },
    { status: 400, body: { code: "verify_link_invalid", detail: "x" } },
  ]);
  renderAt("/verify/bad", verifyRoute);
  expect(await screen.findByRole("alert")).toHaveTextContent(VERIFY_INVALID_TEXT);
});

test("settings_banner_send_link_shows_sent", async () => {
  const calls = mockApi([{ status: 200, body: {} }]);
  renderAt("/banner", <Route path="/banner" element={<VerifyEmailBanner />} />);
  expect(screen.getByText(VERIFY_BANNER_TEXT)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Send link" }));
  expect(await screen.findByText("Sent. Check your inbox.")).toBeInTheDocument();
  expect(calls).toEqual([{ method: "POST", path: "/auth/verify-email/send", body: undefined }]);
});

test("settings_banner_shows_send_failure", async () => {
  mockApi([{ status: 502, body: { code: "email_send_failed", detail: "Couldn't send the email. Try again later." } }]);
  renderAt("/banner", <Route path="/banner" element={<VerifyEmailBanner />} />);
  fireEvent.click(screen.getByRole("button", { name: "Send link" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't send the email. Try again later.");
});

test("forgot_password_link_only_in_sign_in_mode", () => {
  mockApi([]);
  renderAt(
    "/login",
    <Route path="/login" element={<AuthForm googleEnabled={false} canRegister onSignedIn={() => {}} />} />,
  );
  expect(screen.getByRole("link", { name: "Forgot password?" })).toHaveAttribute("href", "/forgot");
  fireEvent.click(screen.getByRole("button", { name: "Create account" }));
  expect(screen.queryByRole("link", { name: "Forgot password?" })).not.toBeInTheDocument();
});

const profile = (email_verified: boolean) => ({ id: 1, display_name: "Ann", email: "ann@example.com", main_group_id: 1, email_verified });

test("settings_banner_only_for_an_unverified_profile", () => {
  mockApi([]);
  const cases: [string, object | undefined, boolean][] = [
    ["unverified profile", { ...ME, authenticated: true, profile: profile(false) }, true],
    ["verified profile", { ...ME, authenticated: true, profile: profile(true) }, false],
    ["guest without a profile", { ...ME, guest_memberships: [7] }, false],
    ["me not loaded yet", undefined, false],
  ];
  for (const [name, me, shown] of cases) {
    const { unmount } = render(
      <QueryClientProvider client={new QueryClient()}>
        <VerifyEmailGate me={me as Parameters<typeof VerifyEmailGate>[0]["me"]} />
      </QueryClientProvider>,
    );
    expect(screen.queryByText(VERIFY_BANNER_TEXT) !== null, name).toBe(shown);
    unmount();
  }
});
