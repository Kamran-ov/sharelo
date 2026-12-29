// Ticket 085: what the app shows in a demo, and that nothing of it mixes with the real app on the same device.
import { readFileSync } from "node:fs";
import path from "node:path";

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { Outlet, Route, Routes } from "react-router-dom";

import App from "./App";
import { api, type ExpenseRow, type GroupDetail, type Transfer } from "./api";
import PaymentDetails from "./components/PaymentDetails";
import { NewReceipts, StoredReceipts, useFormFiles } from "./components/Receipts";
import Remind from "./components/Remind";
import { AccountSection, DangerSection, ExportSection } from "./desktop/settings/AccountSections";
import { MembersSection } from "./desktop/settings/MembersSection";
import { settingsSections } from "./desktop/screens/DesktopSettings";
import { makeGroup, mockApi, renderWith, row, type Call } from "./desktop/testkit";
import { apiUrl, appBase, hasEnded, kept, NOT_IN_DEMO, ownName, setDemoForTests, setEndedForTests } from "./lib/demo";
import { receiptUrl } from "./lib/receiptUploads";
import Account from "./pages/Account";
import Login from "./pages/Login";
import NotificationSettings from "./pages/NotificationSettings";
import Settings, { EmailOffBanner } from "./pages/Settings";

const profile = { id: 1, display_name: "Alex", email: "alex@example.com", main_group_id: 1, email_verified: true, must_confirm: false, has_password: false, google_linked: false };
const meBody = (over: object = {}) => ({
  authenticated: true,
  profile,
  guest_memberships: [],
  guest_refused: [],
  email_enabled: false,
  google_enabled: false,
  can_register: true,
  registration_open: true,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: { commit: null, deployed_at: null },
  demo: { ends_at: "2026-12-30T13:05:00Z" },
  ...over,
});
const STORAGE = { files: 0, bytes: 0, deleted_bytes: 0 };
const group = makeGroup({ share_token: null, can_invite: false, receipt_storage: STORAGE, paused_rules: [] } as unknown as Partial<GroupDetail>);

beforeEach(() => setDemoForTests(true));
afterEach(() => {
  setDemoForTests(false);
  setEndedForTests(false);
  localStorage.clear();
  vi.unstubAllGlobals();
});

/** `mockApi` knows the real address; the demo's is the same behind /demo. */
function demoApi(me: object = {}, routes: Parameters<typeof mockApi>[0] = {}): Call[] {
  const calls = mockApi({
    "GET ": () => ({ json: [] }),
    "GET /me": () => ({ json: meBody(me) }),
    "GET /groups/1/": (c) => ({ json: c.path === "/groups/1/" ? group : c.path.includes("category-defaults") ? {} : c.path.includes("status") ? { last_run_at: null } : [] }),
    ...routes,
  });
  const inner = globalThis.fetch;
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => inner(url.replace(/^\/demo\/api/, "/api"), init));
  return calls;
}

// ---- addresses and names ----

test("every address and every name on the device is the demo's own", async () => {
  expect([appBase(), apiUrl("/me"), receiptUrl(1, 2, "x")]).toEqual(["/demo", "/demo/api/me", "/demo/api/groups/1/expenses/2/receipts/x/"]);
  expect(ownName("sharelo-outbox")).toBe("sharelo-outbox-demo");
  localStorage.setItem("sharelo.lastGroup", "7");
  expect(kept.getItem("sharelo.lastGroup")).toBeNull();
  kept.setItem("sharelo.lastGroup", "9");
  expect(localStorage.getItem("sharelo.lastGroup")).toBe("7");
  kept.removeItem("sharelo.lastGroup");
  expect(localStorage.getItem("sharelo.lastGroup")).toBe("7");

  const fetched = vi.fn(async () => new Response("{}"));
  vi.stubGlobal("fetch", fetched);
  await api("GET", "/categories/");
  expect(fetched).toHaveBeenCalledWith("/demo/api/categories/", expect.anything());
});

test("outside a demo nothing changes", () => {
  setDemoForTests(false);
  expect([appBase(), apiUrl("/me"), ownName("sharelo")]).toEqual(["", "/api/me", "sharelo"]);
  kept.setItem("k", "1");
  expect(localStorage.getItem("k")).toBe("1");
});

test("the sentences are the server's", () => {
  const rules = readFileSync(path.resolve(__dirname, "../../backend/sharelo/demo/rules.py"), "utf8");
  for (const said of Object.values(NOT_IN_DEMO)) expect(rules).toContain(`"${said}"`);
});

// ---- blocked places: the sentence instead of the button, and the button outside a demo ----

const inOutlet = (ui: ReactNode) => (
  <Routes>
    <Route element={<Outlet context={group} />}>
      <Route path="*" element={ui} />
    </Route>
  </Routes>
);
const real = makeGroup({ can_invite: true, receipt_storage: STORAGE, paused_rules: [] } as unknown as Partial<GroupDetail>);
const NewForm = () => <NewReceipts form={useFormFiles()} />;
const debt = { from_member: 2, to_member: 1, amount_cents: 500 } as Transfer;
const p = profile as Parameters<typeof PaymentDetails>[0]["profile"];

test.each<[string, keyof typeof NOT_IN_DEMO, () => ReactNode, number, () => Element | null]>([
  ["share link, phone", "invite", () => inOutlet(<Settings />), 1, () => screen.queryByTestId("share-url")],
  ["share link, desktop", "invite", () => <MembersSection group={group} />, 1, () => screen.queryByTestId("share-url")],
  ["receipts of a new expense", "receipts", () => <NewForm />, 1, () => screen.queryByLabelText("Take photo")],
  ["receipts of a stored expense", "receipts", () => <StoredReceipts groupId={1} row={row() as ExpenseRow} />, 1, () => screen.queryByLabelText("Choose files")],
  ["payment details", "payment", () => <PaymentDetails profile={p} />, 1, () => screen.queryByTestId("payment-details")],
  ["reminder", "remind", () => <Remind group={real} transfer={debt} />, 1, () => screen.queryByRole("button", { name: "Share message" })],
  ["notifications", "push", () => <NotificationSettings me={meBody() as never} />, 1, () => screen.queryByTestId("notifications")],
  ["address and password, desktop", "account", () => <AccountSection profile={{ ...p, has_password: true }} />, 2, () => screen.queryByTestId("new-email-input")],
  ["delete, desktop", "account", () => <DangerSection profile={p} googleEnabled={false} />, 1, () => screen.queryByTestId("delete-account")],
])("%s", async (_name, what, ui, times, button) => {
  demoApi();
  renderWith(ui());
  const notes = await screen.findAllByText(NOT_IN_DEMO[what]);
  expect(notes).toHaveLength(times);
  expect((await screen.findAllByRole("link", { name: "Create account" }))[0]).toHaveAttribute("href", "/login?new");
  expect(button()).toBeNull();
});

test("the same places outside a demo have their buttons", async () => {
  setDemoForTests(false);
  demoApi({ demo: null, push_public_key: "k" }, { "GET /account/payment-details": () => ({ json: { revolut: "", wise: "", paypal: "", iban: "", iban_holder: "" } }) });
  renderWith(
    <>
      <MembersSection group={real} />
      <NewForm />
      <PaymentDetails profile={p} />
      <Remind group={real} transfer={debt} />
      <NotificationSettings me={meBody({ push_public_key: "k" }) as never} />
      <AccountSection profile={{ ...p, has_password: true }} />
      <DangerSection profile={p} googleEnabled={false} />
    </>,
  );
  expect(await screen.findByTestId("payment-details")).toBeInTheDocument();
  for (const id of ["share-url", "notifications", "new-email-input", "delete-account"]) expect(screen.getByTestId(id)).toBeInTheDocument();
  expect(screen.getByLabelText("Take photo")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Share message" })).toBeInTheDocument();
  expect(screen.queryByTestId("not-in-demo")).toBeNull();
});

test("the phone's account page: three things need an account, the download works", async () => {
  demoApi();
  renderWith(<Account />);
  expect(await screen.findAllByText(NOT_IN_DEMO.account)).toHaveLength(3);
  expect(screen.getByText(NOT_IN_DEMO.payment)).toBeInTheDocument();
  expect(screen.queryByTestId("delete-account")).toBeNull();
  expect(screen.getByTestId("export-link")).toHaveAttribute("href", "/demo/api/account/export");
});

test("desktop settings: notifications are listed with the reason, the download is the demo's", () => {
  expect(settingsSections(null, meBody() as never, 1).map((s) => s.key)).toContain("notifications");
  demoApi();
  renderWith(<ExportSection />);
  expect(screen.getByTestId("export-link")).toHaveAttribute("href", "/demo/api/account/export");
});

test("no warning about mails that are off", () => {
  renderWith(<EmailOffBanner me={meBody() as never} protocol="https:" />);
  expect(screen.queryByRole("alert")).toBeNull();
});

// ---- the app around it ----

test("the line on top, with and without a way to sign up", async () => {
  demoApi();
  const { unmount } = renderWith(<App />, "/groups");
  const bar = await screen.findByTestId("demo-bar");
  await waitFor(() => expect(bar).toHaveTextContent("Demo · Invented data, deleted 30 Dec, 14:05"));
  expect(within(bar).getByRole("link", { name: "Create account" })).toHaveAttribute("href", "/login?new");
  expect(screen.getByRole("button", { name: "Leave the demo" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  unmount();

  demoApi({ can_register: false });
  renderWith(<App />, "/groups");
  await waitFor(() => expect(screen.getByTestId("demo-bar")).toHaveTextContent("deleted"));
  expect(within(screen.getByTestId("demo-bar")).queryByRole("link")).toBeNull();
});

test("a real account sees no line", async () => {
  setDemoForTests(false);
  demoApi({ demo: null });
  renderWith(<App />, "/groups");
  expect(await screen.findByRole("button", { name: "Sign out" })).toBeInTheDocument();
  expect(screen.queryByTestId("demo-bar")).toBeNull();
});

test.each(["/import", "/import?source=bank", "/settings/bank-formats/new", "/g/1/bank-import"])("%s says that importing needs an account", async (address) => {
  demoApi();
  renderWith(<App />, address);
  expect(await screen.findByText(NOT_IN_DEMO.import)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Back to groups" })).toHaveAttribute("href", "/groups");
  expect(document.querySelector("input[type=file]")).toBeNull();
});

test.each(["/login", "/join/abc", "/reset/x/y", "/verify/x"])("%s inside a demo leads to its groups", async (address) => {
  demoApi();
  renderWith(<App />, address);
  expect(await screen.findByRole("heading", { name: "Groups" })).toBeInTheDocument();
});

test("an ended demo says so on any page, and offers a new one", async () => {
  const go = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign: go });
  demoApi({}, { "GET /groups/": () => ({ status: 410, json: { code: "demo_ended", detail: "This demo has ended." } }), "POST /demo/start": () => ({ json: { group_id: 5, ends_at: "" } }) });
  renderWith(<App />, "/groups");
  expect(await screen.findByRole("heading", { name: "This demo has ended" })).toBeInTheDocument();
  expect(screen.queryByTestId("demo-bar")).toBeNull();
  expect(await screen.findByRole("link", { name: "Create account" })).toHaveAttribute("href", "/login?new");
  await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Start a new one" })));
  await waitFor(() => expect(go).toHaveBeenCalledWith("/demo/g/5/expenses"));
});

test("a full server says so on the ended page", async () => {
  setEndedForTests(true);
  demoApi({}, { "POST /demo/start": () => ({ status: 429, json: { code: "demo_full", detail: "demo_full: Too many demos are open right now. Please try again later." } }) });
  renderWith(<App />, "/groups");
  fireEvent.click(await screen.findByRole("button", { name: "Start a new one" }));
  expect(await screen.findByText("Too many demos are open right now. Please try again later.")).toBeInTheDocument();
});

test("410 with this code means nothing outside a demo", async () => {
  setDemoForTests(false);
  mockApi({ "GET ": () => ({ status: 410, json: { code: "demo_ended", detail: "x" } }) });
  await expect(api("GET", "/groups/")).rejects.toMatchObject({ code: "demo_ended" });
  expect(hasEnded()).toBe(false);
});

// ---- the way from the landing page ----

test.each([
  ["/login?new", "Create account"],
  ["/login", "Sign in"],
])("%s starts with the form %s", async (address, heading) => {
  setDemoForTests(false);
  demoApi({ authenticated: false, profile: null, demo: null });
  renderWith(<Login />, address);
  await waitFor(() => expect(screen.getByRole("heading")).toHaveTextContent(heading));
});
