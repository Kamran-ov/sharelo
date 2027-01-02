import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { readFileSync } from "node:fs";
import path from "node:path";

import type { Me } from "./api";
import { signOut, urlBase64ToUint8Array } from "./lib/push";
import NotificationSettings, { IPHONE_HINT } from "./pages/NotificationSettings";

const ENDPOINT = "https://fcm.googleapis.com/fcm/send/this-device";

const ME = {
  authenticated: true,
  profile: { id: 1, display_name: "Ann", email: "a@example.com", main_group_id: 1, email_verified: true, must_confirm: false, has_password: true, google_linked: false },
  guest_memberships: [],
  guest_refused: [],
  google_enabled: false,
  registration_open: false,
  can_register: false,
  email_enabled: false,
  push_public_key: "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U",
  ai: null,
  time_zone: "Europe/Rome",
  version: { commit: null, deployed_at: null },
} as Me;

type Call = { method: string; path: string; body: unknown };

/** GET /api/me answers ME; `reply` decides every other call (default 200 {}). */
function mockApi(reply: (c: Call) => { status: number; body: unknown } = () => ({ status: 200, body: {} })) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      if (path === "/me") return new Response(JSON.stringify(ME), { status: 200 });
      const call = { method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(String(init.body)) : undefined };
      calls.push(call);
      const r = reply(call);
      return new Response(r.status === 204 ? null : JSON.stringify(r.body), { status: r.status });
    }),
  );
  return calls;
}

/** A browser with push support and (optionally) a subscription on this device. */
function fakeBrowser(subscribed: boolean) {
  const unsubscribe = vi.fn(async () => true);
  const sub = subscribed ? { endpoint: ENDPOINT, unsubscribe, toJSON: () => ({ keys: { p256dh: "p", auth: "a" } }) } : null;
  const subscribe = vi.fn(async () => ({ endpoint: ENDPOINT, unsubscribe, toJSON: () => ({ keys: { p256dh: "p", auth: "a" } }) }));
  const reg = { pushManager: { getSubscription: vi.fn(async () => sub), subscribe } };
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: { getRegistration: vi.fn(async () => reg), ready: Promise.resolve(reg) },
  });
  vi.stubGlobal("PushManager", function PushManager() {});
  vi.stubGlobal("Notification", { permission: "default", requestPermission: vi.fn(async () => "granted") });
  return { unsubscribe, subscribe };
}

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "serviceWorker");
});

function renderSection(me: Me | undefined) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NotificationSettings me={me} />
    </QueryClientProvider>,
  );
}

test("sign-out unsubscribes this device before logout", async () => {
  const { unsubscribe } = fakeBrowser(true);
  const calls = mockApi((c) => ({ status: c.method === "DELETE" ? 204 : 200, body: {} }));
  await signOut();
  expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(["DELETE /push/subscriptions", "POST /auth/logout"]);
  expect(calls[0].body).toEqual({ endpoint: ENDPOINT });
  expect(unsubscribe).toHaveBeenCalledOnce();
});

test("sign-out still signs out when the DELETE fails", async () => {
  const { unsubscribe } = fakeBrowser(true);
  const calls = mockApi((c) => (c.method === "DELETE" ? { status: 500, body: { code: "server_error" } } : { status: 200, body: {} }));
  await signOut();
  expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(["DELETE /push/subscriptions", "POST /auth/logout"]);
  expect(unsubscribe).toHaveBeenCalledOnce();
});

test("sign-out without push support only logs out", async () => {
  const calls = mockApi();
  await signOut();
  expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(["POST /auth/logout"]);
});

test("notifications section is hidden without a public key", () => {
  mockApi();
  renderSection({ ...ME, push_public_key: null });
  expect(screen.queryByTestId("notifications")).toBeNull();
});

test("notifications section is hidden for a guest", () => {
  mockApi();
  renderSection({ ...ME, authenticated: false, profile: null });
  expect(screen.queryByTestId("notifications")).toBeNull();
});

test("notifications section shows the iPhone hint without push support", async () => {
  mockApi((c) => ({ status: 200, body: c.path === "/notifications" ? { expenses: true, payments: true, weekly: false, budgets: true } : {} }));
  renderSection(ME);
  expect(await screen.findByText(IPHONE_HINT)).toBeInTheDocument();
});

test("enable on this device subscribes and posts the subscription", async () => {
  const { subscribe } = fakeBrowser(false);
  const calls = mockApi((c) => ({ status: c.method === "POST" ? 201 : 200, body: c.path === "/notifications" ? { expenses: true, payments: true, weekly: false, budgets: true } : {} }));
  renderSection(ME);
  fireEvent.click(await screen.findByRole("button", { name: "Enable on this device" }));
  expect(await screen.findByRole("button", { name: "Turn off on this device" })).toBeInTheDocument();
  expect(subscribe).toHaveBeenCalledOnce();
  expect(calls.find((c) => c.method === "POST")).toEqual({ method: "POST", path: "/push/subscriptions", body: { endpoint: ENDPOINT, keys: { p256dh: "p", auth: "a" } } });
});

test("toggles show the saved preferences and PATCH one change", async () => {
  fakeBrowser(true);
  const calls = mockApi((c) => ({
    status: 200,
    body: c.method === "PATCH" ? { expenses: true, payments: true, weekly: true, budgets: true } : { expenses: true, payments: true, weekly: false, budgets: true },
  }));
  renderSection(ME);
  const weekly = await screen.findByTestId("pref-weekly");
  await waitFor(() => expect(screen.getByTestId("pref-expenses")).toBeChecked());
  expect(weekly).not.toBeChecked();
  fireEvent.click(weekly);
  await waitFor(() => expect(screen.getByTestId("pref-weekly")).toBeChecked());
  expect(calls.filter((c) => c.method === "PATCH")).toEqual([{ method: "PATCH", path: "/notifications", body: { weekly: true } }]);
});

test("a refused toggle rolls back", async () => {
  fakeBrowser(true);
  mockApi((c) => (c.method === "PATCH" ? { status: 400, body: { code: "invalid_request", detail: "no" } } : { status: 200, body: { expenses: true, payments: true, weekly: false, budgets: true } }));
  renderSection(ME);
  const expenses = await screen.findByTestId("pref-expenses");
  await waitFor(() => expect(expenses).toBeChecked());
  fireEvent.click(expenses);
  expect(await screen.findByText("no")).toBeInTheDocument();
  expect(screen.getByTestId("pref-expenses")).toBeChecked();
});

test("urlBase64ToUint8Array decodes a VAPID key to 65 bytes", () => {
  const bytes = urlBase64ToUint8Array(ME.push_public_key!);
  expect(bytes.length).toBe(65);
  expect(bytes[0]).toBe(4); // uncompressed P-256 point
});

// ---- service worker handlers (public/push-sw.js) ----

type Listener = (event: Record<string, unknown>) => void;

function loadWorker(windows: { url: string; focus: () => Promise<unknown>; navigate: (u: string) => Promise<unknown> }[] = []) {
  const listeners: Record<string, Listener> = {};
  const openWindow = vi.fn(async () => null);
  const showNotification = vi.fn(async () => undefined);
  const self = {
    addEventListener: (name: string, fn: Listener) => (listeners[name] = fn),
    location: { origin: "https://sharelo.example" },
    registration: { showNotification },
    clients: { matchAll: vi.fn(async () => windows), openWindow },
  };
  const source = readFileSync(path.resolve(__dirname, "..", "public", "push-sw.js"), "utf8");
  new Function("self", source)(self);
  return { listeners, openWindow, showNotification };
}

async function click(listeners: Record<string, Listener>, url: unknown) {
  let done: Promise<unknown> = Promise.resolve();
  listeners.notificationclick({ notification: { close: () => undefined, data: { url } }, waitUntil: (p: Promise<unknown>) => (done = p) });
  await done;
}

test("tapping a notification opens its page", async () => {
  const { listeners, openWindow } = loadWorker();
  await click(listeners, "/g/3/balances");
  expect(openWindow).toHaveBeenCalledWith("/g/3/balances");
});

test("tapping a notification never opens another origin", async () => {
  const { listeners, openWindow } = loadWorker();
  await click(listeners, "https://evil.example/x");
  await click(listeners, "//evil.example/x");
  expect(openWindow.mock.calls).toEqual([["/groups"], ["/groups"]]);
});

test("tapping focuses an open app window and navigates it", async () => {
  const navigate = vi.fn(async () => null);
  const win = { url: "https://sharelo.example/groups", focus: vi.fn(async () => win), navigate };
  const { listeners, openWindow } = loadWorker([win]);
  await click(listeners, "/g/1/expenses#expense-9");
  expect(navigate).toHaveBeenCalledWith("/g/1/expenses#expense-9");
  expect(openWindow).not.toHaveBeenCalled();
});

test("a push shows its title, body and tag", async () => {
  const { listeners, showNotification } = loadWorker();
  let done: Promise<unknown> = Promise.resolve();
  listeners.push({
    data: { json: () => ({ title: "Home", body: "Ann added Pizza 42.10", url: "/g/1/expenses#expense-9", tag: "expense-9" }) },
    waitUntil: (p: Promise<unknown>) => (done = p),
  });
  await done;
  expect(showNotification).toHaveBeenCalledWith("Home", expect.objectContaining({ body: "Ann added Pizza 42.10", tag: "expense-9", data: { url: "/g/1/expenses#expense-9" } }));
});

test("test_failed_forget_keeps_the_browser_subscribed_and_the_toggle_on", async () => {
  const { unsubscribe } = fakeBrowser(true);
  mockApi((c) => (c.method === "DELETE" ? { status: 500, body: { code: "server_error", detail: "boom" } } : { status: 200, body: { expenses: true, payments: true, weekly: false, budgets: true } }));
  renderSection(ME);
  fireEvent.click(await screen.findByRole("button", { name: "Turn off on this device" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(unsubscribe).not.toHaveBeenCalled();
  expect(screen.getByTestId("device-state")).toHaveTextContent("On for this device.");
  expect(screen.getByRole("button", { name: "Turn off on this device" })).toBeEnabled();
});

test("test_failed_preferences_show_retry_and_retry_recovers", async () => {
  fakeBrowser(true);
  let fail = true;
  mockApi(() => (fail ? { status: 500, body: { code: "server_error" } } : { status: 200, body: { expenses: true, payments: true, weekly: false, budgets: true } }));
  renderSection(ME);
  expect(await screen.findByText("Could not load your notification choices.")).toBeInTheDocument();
  fail = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(screen.getByTestId("pref-expenses")).toBeChecked());
});

test("an untouched preference keeps its state after the save response replaces the cache", async () => {
  // 039: all four non-default; one toggled; the server answers with the full saved object.
  fakeBrowser(true);
  const saved = { expenses: false, payments: false, weekly: true, budgets: false };
  mockApi((c) => ({ status: 200, body: c.method === "PATCH" ? { ...saved, ...(c.body as object) } : saved }));
  renderSection(ME);
  await waitFor(() => expect(screen.getByTestId("pref-weekly")).toBeChecked());
  fireEvent.click(screen.getByTestId("pref-payments"));
  await waitFor(() => expect(screen.getByTestId("pref-payments")).toBeChecked());
  expect(screen.getByTestId("pref-expenses")).not.toBeChecked();
  expect(screen.getByTestId("pref-weekly")).toBeChecked();
  expect(screen.getByTestId("pref-budgets")).not.toBeChecked();
});

test("a failed save rolls all four preferences back", async () => {
  fakeBrowser(true);
  const saved = { expenses: false, payments: false, weekly: true, budgets: false };
  mockApi((c) => (c.method === "PATCH" ? { status: 500, body: { code: "server_error", detail: "down" } } : { status: 200, body: saved }));
  renderSection(ME);
  await waitFor(() => expect(screen.getByTestId("pref-weekly")).toBeChecked());
  fireEvent.click(screen.getByTestId("pref-budgets"));
  expect(await screen.findByText("down")).toBeInTheDocument();
  expect(screen.getByTestId("pref-expenses")).not.toBeChecked();
  expect(screen.getByTestId("pref-payments")).not.toBeChecked();
  expect(screen.getByTestId("pref-weekly")).toBeChecked();
  expect(screen.getByTestId("pref-budgets")).not.toBeChecked();
});
