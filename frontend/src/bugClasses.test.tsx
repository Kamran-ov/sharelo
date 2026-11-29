// Ticket 044: component-level guards for bug classes 11 (email off), 23 (effect dependency
// re-runs) and 24 (CSRF read per request). Page-level ones live next to their page's tests.
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";

import { api, type Me } from "./api";
import GoogleButton from "./components/GoogleButton";
import Sheet from "./components/Sheet";
import { EMAIL_OFF_TEXT, EmailOffBanner } from "./pages/Settings";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  delete window.google;
  document.head.querySelectorAll("script").forEach((s) => s.remove());
});

// ---- class 23: Sheet keeps the field's focus across parent re-renders ----

function SheetHost() {
  const [n, setN] = useState(0);
  const [closed, setClosed] = useState<number | null>(null);
  return (
    <>
      <button onClick={() => setN(n + 1)}>rerender</button>
      <span data-testid="closed">{closed ?? ""}</span>
      {/* An inline onClose, a new function on every render, like Expenses passes. */}
      <Sheet title="New expense" onClose={() => setClosed(n)}>
        <input aria-label="Amount" />
      </Sheet>
    </>
  );
}

test("test_sheet_does_not_steal_focus_when_the_parent_re_renders", () => {
  render(<SheetHost />);
  expect(document.activeElement).toBe(screen.getByRole("dialog")); // focused once, on open
  const input = screen.getByLabelText("Amount");
  input.focus();
  // fireEvent.click moves no focus in jsdom: only the parent's re-render could.
  fireEvent.click(screen.getByText("rerender"));
  fireEvent.click(screen.getByText("rerender"));
  expect(document.activeElement).toBe(input);
});

test("test_sheet_escape_calls_the_latest_on_close", () => {
  render(<SheetHost />);
  fireEvent.click(screen.getByText("rerender"));
  fireEvent.click(screen.getByText("rerender"));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByTestId("closed")).toHaveTextContent("2");
});

// ---- class 23: GoogleButton loads Google once ----

function GoogleHost({ onToken }: { onToken: (t: string) => void }) {
  const [n, setN] = useState(0);
  return (
    <>
      <button onClick={() => setN(n + 1)}>rerender {n}</button>
      <GoogleButton enabled onCredential={(t) => onToken(`${n}:${t}`)} />
    </>
  );
}

test("test_google_button_appends_one_script_and_initialises_once", () => {
  vi.stubEnv("VITE_GOOGLE_CLIENT_ID", "client-id");
  const tokens: string[] = [];
  render(<GoogleHost onToken={(t) => tokens.push(t)} />);
  fireEvent.click(screen.getByText(/rerender/));
  fireEvent.click(screen.getByText(/rerender/));
  fireEvent.click(screen.getByText(/rerender/));
  const scripts = document.head.querySelectorAll('script[src="https://accounts.google.com/gsi/client"]');
  expect(scripts).toHaveLength(1);
  let callback: ((r: { credential: string }) => void) | undefined;
  const initialize = vi.fn((cfg: { callback: (r: { credential: string }) => void }) => {
    callback = cfg.callback;
  });
  window.google = { accounts: { id: { initialize, renderButton: vi.fn() } } };
  scripts[0].dispatchEvent(new Event("load"));
  expect(initialize).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText(/rerender/));
  expect(initialize).toHaveBeenCalledTimes(1);
  callback!({ credential: "tok" });
  expect(tokens).toEqual(["4:tok"]); // the latest onCredential, not the first render's
});

// ---- class 24: the CSRF token is read on every request ----

test("test_each_request_sends_the_csrf_cookie_current_at_that_moment", async () => {
  const sent: (string | null)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init?: RequestInit) => {
      sent.push(new Headers(init?.headers).get("X-CSRFToken"));
      return new Response("{}", { status: 200 });
    }),
  );
  document.cookie = "csrftoken=before-sign-in";
  await api("POST", "/auth/google", { id_token: "x" });
  document.cookie = "csrftoken=rotated-by-login"; // what the sign-in response sets
  await api("POST", "/groups/", { name: "Trip", currency: "EUR" });
  expect(sent).toEqual(["before-sign-in", "rotated-by-login"]);
});

// ---- class 11: email off on the server ----

const me = (emailEnabled: boolean) => ({ email_enabled: emailEnabled }) as Me;

test("test_email_off_banner_shows_over_https_when_the_server_has_no_email", () => {
  render(<EmailOffBanner me={me(false)} protocol="https:" />);
  expect(screen.getByRole("alert")).toHaveTextContent(EMAIL_OFF_TEXT);
});

test("test_email_off_banner_is_hidden_with_email_on_or_over_http", () => {
  const { container, rerender } = render(<EmailOffBanner me={me(true)} protocol="https:" />);
  expect(container).toBeEmptyDOMElement();
  rerender(<EmailOffBanner me={me(false)} protocol="http:" />);
  expect(container).toBeEmptyDOMElement();
});
