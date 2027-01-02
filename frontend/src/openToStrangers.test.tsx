// Ticket 084: limits, an unconfirmed address, a blocked account, and the two pages of words.
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import { api, type GroupDetail } from "./api";
import AuthForm from "./components/AuthForm";
import { NewReceipts, useFormFiles, UploadNotices } from "./components/Receipts";
import { stateText } from "./components/Waiting";
import { MembersSection } from "./desktop/settings/MembersSection";
import { AccountSection } from "./desktop/settings/AccountSections";
import { makeGroup, mockApi, renderWith, type Routes as Canned } from "./desktop/testkit";
import { privacy, terms, type About } from "./lib/legal";
import type { Waiting } from "./lib/outbox";
import { forgetUploads, sendReceipts } from "./lib/receiptUploads";
import Account from "./pages/Account";
import BankImport from "./pages/BankImport";
import { groupKey } from "./pages/GroupShell";
import Groups from "./pages/Groups";
import Join from "./pages/Join";
import Legal from "./pages/Legal";
import Login from "./pages/Login";
import Settings from "./pages/Settings";

afterEach(() => {
  forgetUploads();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const profile = (over: object = {}) => ({ id: 1, display_name: "Ann", email: "ann@example.com", main_group_id: 1, email_verified: false, must_confirm: true, has_password: true, google_linked: false, ...over });
const meBody = (p: object | null) => ({ authenticated: p !== null, profile: p, guest_memberships: [], guest_refused: [], email_enabled: true, google_enabled: false, can_register: true, registration_open: true, push_public_key: null });
const refusal = (status: number, code: string, text: string) => () => ({ status, json: { code, detail: `${code}: ${text}` } });
const said = (code: string, text: string) => ({ code, text });

// ---- not confirmed ----

const unconfirmedGroup = makeGroup({ share_token: null, can_invite: false } as Partial<GroupDetail>);

function openSettings(layout: "phone" | "desktop", group: GroupDetail, p: object, more: Canned = {}) {
  const calls = mockApi({
    "GET ": () => ({ json: [] }),
    "GET /me": () => ({ json: meBody(p) }),
    "GET /groups/1/": (c) => ({ json: c.path === "/groups/1/" ? group : c.path.includes("category-defaults") ? {} : c.path.includes("recurring/status") ? { last_run_at: null } : [] }),
    "POST /auth/verify-email/send": () => ({ json: {} }),
    ...more,
  });
  const Live = ({ children }: { children: (g: GroupDetail) => ReactNode }) => {
    const { data } = useQuery({ queryKey: groupKey("1"), queryFn: () => api<GroupDetail>("GET", "/groups/1/"), staleTime: Infinity });
    return data ? <>{children(data)}</> : null;
  };
  renderWith(
    <Live>
      {(g) =>
        layout === "desktop" ? (
          <MembersSection group={g} />
        ) : (
          <Routes>
            <Route element={<Outlet context={g} />}>
              <Route path="*" element={<Settings />} />
            </Route>
          </Routes>
        )
      }
    </Live>,
  );
  return calls;
}

test.each(["phone", "desktop"] as const)("unconfirmed on %s: no share link, and the way to confirm", async (layout) => {
  const calls = openSettings(layout, unconfirmedGroup, profile());
  const note = await screen.findByTestId("confirm-first");
  expect(note).toHaveTextContent("Confirm your email first. Then you can invite people.");
  expect(screen.queryByTestId("share-url")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Replace link" })).not.toBeInTheDocument();
  expect(document.body.textContent).not.toContain("/join/null");
  fireEvent.click(within(note).getByRole("button", { name: "Send the mail again" }));
  expect(await within(note).findByRole("status")).toHaveTextContent("Sent. Check your inbox.");
  expect(calls.filter((c) => c.method === "POST").map((c) => c.path)).toEqual(["/auth/verify-email/send"]);
});

test.each(["phone", "desktop"] as const)("confirmed on %s: the link is there", async (layout) => {
  openSettings(layout, makeGroup({ can_invite: true } as Partial<GroupDetail>), profile({ email_verified: true, must_confirm: false }));
  expect(await screen.findByTestId("share-url")).toHaveTextContent("/join/tok");
  expect(screen.queryByTestId("confirm-first")).not.toBeInTheDocument();
});

test("unconfirmed: payment details and changing the address say so instead of failing at the end", async () => {
  mockApi({ "GET ": () => ({ json: [] }), "GET /me": () => ({ json: meBody(profile()) }) });
  renderWith(<AccountSection profile={profile()} />);
  expect(await screen.findByTestId("confirm-first")).toHaveTextContent("If the address is wrong, delete this account and sign up again.");
  expect(screen.queryByTestId("new-email-input")).not.toBeInTheDocument();
});

function FormReceipts() {
  const form = useFormFiles();
  return <NewReceipts form={form} />;
}

test.each([
  [true, "Confirm your email first. Then you can add receipts."],
  [false, null],
])("receipts with must_confirm %s", async (must_confirm, text) => {
  mockApi({ "GET /me": () => ({ json: meBody(profile({ must_confirm })) }) });
  renderWith(<FormReceipts />);
  if (text) {
    expect(await screen.findByTestId("confirm-first")).toHaveTextContent(text);
    expect(screen.queryByRole("button", { name: "Choose files" })).not.toBeInTheDocument();
  } else {
    expect(await screen.findByRole("button", { name: "Choose files" })).toBeEnabled();
    expect(screen.queryByTestId("confirm-first")).not.toBeInTheDocument();
  }
});

// ---- limits: what was typed stays ----

test("group limit: the sentence, and the form as typed", async () => {
  mockApi({
    "GET ": () => ({ json: [] }),
    "GET /me": () => ({ json: meBody(profile({ must_confirm: false })) }),
    "POST /groups/": refusal(409, "limit_groups", "You have created 100 groups, the most for one account."),
  });
  renderWith(<Groups />);
  fireEvent.click(await screen.findByRole("button", { name: "New group" }));
  const name = await screen.findByRole("textbox", { name: "Name" });
  fireEvent.change(name, { target: { value: "Lisbon" } });
  fireEvent.submit(name.closest("form")!);
  expect(await screen.findByText("You have created 100 groups, the most for one account.")).toBeInTheDocument();
  expect(name).toHaveValue("Lisbon");
});

test("member limit: the sentence, and the name as typed", async () => {
  openSettings("desktop", makeGroup({ can_invite: true } as Partial<GroupDetail>), profile({ must_confirm: false }), {
    "POST /groups/1/members/": refusal(409, "limit_members", "A group can have 50 people, also counting those who left."),
  });
  const form = await screen.findByRole("form", { name: "Add person" });
  const input = within(form).getByRole("textbox");
  fireEvent.change(input, { target: { value: "Zoe" } });
  fireEvent.submit(form);
  expect(await within(form).findByRole("alert")).toHaveTextContent(/^A group can have 50 people, also counting those who left\.$/);
  expect(input).toHaveValue("Zoe");
});

test("receipt limit: the sentence, and Retry sends the same file", async () => {
  let full = true;
  const calls = mockApi({
    "GET ": () => ({ json: [] }),
    "POST /groups/1/expenses/5/receipts/": () => (full ? refusal(409, "limit_receipts", "Receipts can take 500 MB in total.")() : { status: 201, json: { id: "r", kind: "photo", bytes: 1 } }),
  });
  // The body is a form here, which the canned server would read as JSON.
  const parse = JSON.parse;
  vi.spyOn(JSON, "parse").mockImplementation((text, ...rest) => (typeof text === "string" ? parse(text, ...rest) : null));
  renderWith(<UploadNotices />);
  const file = { uploadId: "0b8f8a52-3f0e-4a57-9d0e-6f3a2f6f1c11", ready: Promise.resolve({ kind: "photo", blob: new Blob(["x"]) } as never) };
  sendReceipts({ groupId: 1, expenseId: 5, description: "Bread", refresh: async () => undefined }, [file]);
  expect(await screen.findByText(/Receipts can take 500 MB in total\./)).toBeInTheDocument();
  expect(document.body.textContent).not.toContain("limit_receipts");
  full = false;
  fireEvent.click(screen.getByRole("button", { name: /Retry/ }));
  await waitFor(() => expect(screen.queryByText(/500 MB/)).not.toBeInTheDocument());
  expect(calls.filter((c) => c.method === "POST")).toHaveLength(2);
});

test("import limit: the sentence, and the file and the date stay chosen", async () => {
  mockApi({
    "GET ": () => ({ json: [] }),
    "GET /me": () => ({ json: meBody(profile({ must_confirm: false })) }),
    "GET /bank-formats/": () => ({ json: [{ id: 4, name: "Wise" }] }),
    "GET /groups/1/bank-rows/": () => ({ json: { rows: [], counts: { to_review: 0, suggested: 0, possibly_added: 0, done: 0, skipped: 0 }, bulk: { count: 0, totals: [] }, category_splits: {} } }),
    "POST /groups/1/bank-imports/": refusal(409, "limit_import_rows", "This would add 12,000 new rows. 10,000 can be imported in one day. Nothing was imported."),
  });
  const parse = JSON.parse;
  vi.spyOn(JSON, "parse").mockImplementation((text, ...rest) => (typeof text === "string" ? parse(text, ...rest) : null));
  renderWith(
    <Routes>
      <Route element={<Outlet context={makeGroup()} />}>
        <Route path="*" element={<BankImport />} />
      </Route>
    </Routes>,
  );
  fireEvent.change(await screen.findByLabelText("Bank file"), { target: { files: [new File(["x"], "five-years.csv")] } });
  fireEvent.change(screen.getByTestId("from-date"), { target: { value: "2026-01-01" } });
  fireEvent.click(screen.getByTestId("bank-import-file"));
  expect(await screen.findByTestId("upload-error")).toHaveTextContent(/^This would add 12,000 new rows\. 10,000 can be imported in one day\. Nothing was imported\.$/);
  expect(screen.getByText("five-years.csv")).toBeInTheDocument();
  expect(screen.getByTestId("from-date")).toHaveValue("2026-01-01");
  expect(screen.getByTestId("bank-import-file")).toBeEnabled();
});

test("a waiting expense says why, and not that the server had a problem", () => {
  const row = { state: "error", tries: 0, lastTry: Date.now(), reason: said("limit_expenses", "300 expenses were added today, the most for one day. This one can be added tomorrow.") } as Waiting;
  expect(stateText(row, false)).toBe("Not sent yet: 300 expenses were added today, the most for one day. This one can be added tomorrow. It waits here and is sent by itself.");
  expect(stateText({ ...row, reason: undefined, tries: 2 }, false)).toContain("the server answered with an error");
});

// ---- blocked ----

test("a blocked account is told so, with the operator's contact", async () => {
  mockApi({ "POST /auth/login": refusal(403, "account_blocked", "This account is blocked. Contact the operator: help@example.com") });
  renderWith(<AuthForm googleEnabled={false} canRegister emailEnabled onSignedIn={() => undefined} />);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ann@example.com" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "right-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/^This account is blocked\. Contact the operator: help@example\.com$/);
  expect(screen.getByLabelText("Email")).toHaveValue("ann@example.com");
});

// ---- the two pages ----

const FULL: About = {
  operator_name: "Ada Example",
  operator_contact: "ada@example.com",
  operator_address: "Example Street 1, 20100 Milan",
  operator_register: "MI-1234567",
  hosting: "Example Host, Milan",
  backup_days: 14,
  backup_remote_days: 90,
  receipt_days: 30,
  behind_cloudflare: true,
  email_enabled: true,
  push_enabled: true,
  demo_enabled: true, google_enabled: true, ai_enabled: true, ai_lines_days: 30,
  limits: { groups: 100, group_members: 50, expenses_per_day: 300, import_rows: 10000, receipt_mb: 500 },
};
const EMPTY: About = {
  ...FULL,
  operator_name: null,
  operator_contact: null,
  operator_address: null,
  operator_register: null,
  hosting: null,
  backup_remote_days: null,
  behind_cloudflare: false,
  email_enabled: false,
  push_enabled: false,
  google_enabled: false,
  ai_enabled: false,
};

async function openPage(page: "privacy" | "terms", about: About) {
  vi.stubGlobal("scrollTo", vi.fn());
  mockApi({ "GET /about/": () => ({ json: about }) });
  renderWith(<Legal page={page} />);
  await screen.findByRole("heading", { level: 2, name: page === "privacy" ? "Who runs this server" : "What this is" });
  return document.body.textContent!;
}

test("privacy page with everything set", async () => {
  const text = await openPage("privacy", FULL);
  for (const part of [
    "Ada Example.",
    "Contact: ada@example.com",
    "The operator of this server can technically read everything in the database",
    "The server and its disk: Example Host, Milan.",
    "Cloudflare carries every request",
    "Brevo sends the mails",
    "Google, Mozilla, Apple or Microsoft",
    "the sign-in page loads Google's button",
    "Backups: 14 days on the server, and 90 days in a second place.",
    "backups still hold the old data for up to 90 days",
    "A deleted receipt: 30 days",
    "Anthropic gets, when somebody who agreed presses the button: the photo of a receipt",
    "basics and food rules",
    "explicit consent of the person they are about (Article 9(2)(a))",
    "deletes it within 30 days",
    "Anthropic (reading receipts, meal ideas)",
    "What was read from a receipt: 30 days.",
  ])
    expect(text).toContain(part);
});

test("privacy page with nothing set and every service off", async () => {
  const text = await openPage("privacy", EMPTY);
  for (const part of ["The operator of this server has not entered a name yet", "has not entered a contact yet", "has not entered yet where the server stands", "Backups: 14 days on the server. They do not leave it.", "for up to 14 days"])
    expect(text).toContain(part);
  for (const absent of ["Cloudflare carries", "Brevo", "Mozilla", "Google's button", "Anthropic", "Claude", "null", "undefined"]) expect(text).not.toContain(absent);
});

test("terms name the limits of this server", async () => {
  const text = await openPage("terms", FULL);
  expect(text).toContain("100 groups, 50 people in a group, 300 expenses a day, 10,000 imported rows a day and 500 MB of receipts");
  expect(text).toContain("Ada Example");
});

test("no sentence of either page is empty or has a hole", () => {
  for (const about of [FULL, EMPTY])
    for (const s of [...privacy(about), ...terms(about)]) {
      expect((s.text?.length ?? 0) + (s.list?.length ?? 0), s.title).toBeGreaterThan(0);
      for (const line of [...(s.text ?? []), ...(s.list ?? [])]) {
        expect(line).toMatch(/[.]$|Contact: \S+$/); // a full stop would become part of the address
        expect(line).not.toMatch(/null|undefined|NaN|\.\.| {2}/);
      }
    }
});

// 090, KEY 1. A company's name often ends in a full stop.
const OPTIONS: Partial<Record<keyof About, [unknown, unknown]>> = {
  operator_name: ["Example S.r.l.", null],
  operator_contact: ["ada@example.com", null],
  operator_address: ["Example Street 1, 20100 Milan", null],
  operator_register: ["MI-1234567", null],
  hosting: ["Example Host S.p.A.", null],
  backup_remote_days: [90, null],
  behind_cloudflare: [true, false],
  email_enabled: [true, false],
  push_enabled: [true, false],
  google_enabled: [true, false],
  ai_enabled: [true, false],
  demo_enabled: [true, false],
};

function everyCombination(): About[] {
  let all: About[] = [FULL];
  for (const [key, values] of Object.entries(OPTIONS)) all = all.flatMap((a) => values.map((v) => ({ ...a, [key]: v }) as About));
  return all;
}

/** The page as drawn: one entry per heading, line and paragraph. */
function drawn(page: "privacy" | "terms", about: About): string[] {
  const client = new QueryClient();
  client.setQueryData(["about"], about);
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Legal page={page} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const body = new DOMParser().parseFromString(html, "text/html").body;
  return [...body.querySelectorAll("h2, li, section p")].map((e) => e.textContent ?? "");
}

const PARTS = { privacy, terms };
/** The same lines without drawing them, 2,048 times two pages in a moment. */
const written = (page: "privacy" | "terms", about: About) => PARTS[page](about).flatMap((s) => [s.title, ...(s.list ?? []), ...(s.text ?? [])]);

test("the page draws every line that is written, and nothing else", () => {
  for (const about of [FULL, EMPTY]) for (const page of ["privacy", "terms"] as const) expect(drawn(page, about)).toEqual(written(page, about));
});

test("no combination of settings leaves an empty place on either page", () => {
  const all = everyCombination();
  expect(all).toHaveLength(4096);
  const wrong = new Set<string>();
  for (const about of all)
    for (const page of ["privacy", "terms"] as const) {
      const lines = written(page, about);
      for (const line of lines) if (line.trim() === "" || /null|undefined|NaN|\.\.| {2}|[[\]{}<>]|\(\)|:\.?$|, ?[.,]/.test(line)) wrong.add(`${page}: ${line}`);
      const has = (line: string, on: unknown) => {
        if (lines.includes(line) !== Boolean(on)) wrong.add(`${page}: "${line}" ${on ? "is missing" : "is there without its setting"}`);
      };
      has("Example S.r.l.", about.operator_name);
      has("Address: Example Street 1, 20100 Milan.", about.operator_address);
      has("Company number: MI-1234567.", about.operator_register);
      has("Contact: ada@example.com", about.operator_contact);
      for (const label of ["Address:", "Company number:"]) if (lines.filter((l) => l.startsWith(label)).length > 1) wrong.add(`${page}: ${label} twice`);
    }
  expect([...wrong].join("\n")).toBe("");
});

test("a name without a final stop gets one", () => {
  expect(drawn("privacy", FULL)).toContain("Ada Example.");
});

test("the new sections of 090 are on the page", () => {
  const lines = drawn("privacy", FULL);
  for (const title of ["Why the data is used, and on what basis", "Services outside the EU", "People without an account", "Your rights", "Your right to object"]) expect(lines).toContain(title);
  const text = lines.join("\n");
  for (const part of ["Article 6(1)(a)", "Article 6(1)(b)", "Article 6(1)(f)", "within one month", "complain to a data protection authority", "waiting bank rows", "correct an expense"]) expect(text).toContain(part);
  expect(drawn("terms", FULL).join("\n")).toContain("at least 16 years old");
});

test("services outside the EU are named only when this server uses them", () => {
  const outside = (about: About) => {
    const lines = drawn("privacy", about);
    return lines[lines.indexOf("Services outside the EU") + 1];
  };
  for (const name of ["Cloudflare", "Google", "Mozilla", "Splitwise"]) expect(outside(FULL)).toContain(name);
  for (const name of ["Cloudflare", "Google", "Mozilla"]) expect(outside(EMPTY)).not.toContain(name);
  expect(outside(EMPTY)).toContain("Splitwise");
  expect(outside({ ...EMPTY, google_enabled: true })).toContain("Google");
});

test("from one page to the other, in a browser whose scrollTo answers with a promise", async () => {
  vi.stubGlobal("scrollTo", vi.fn(async () => undefined));
  mockApi({ "GET /about/": () => ({ json: FULL }) });
  renderWith(
    <Routes>
      <Route path="/privacy" element={<Legal page="privacy" />} />
      <Route path="/terms" element={<Legal page="terms" />} />
    </Routes>,
    "/privacy",
  );
  await screen.findByRole("heading", { name: "Who runs this server" });
  fireEvent.click(screen.getByRole("link", { name: "Terms" }));
  expect(await screen.findByRole("heading", { name: "What this is" })).toBeInTheDocument();
});

test("the page can be asked for again when the facts do not come", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  let fails = true;
  mockApi({ "GET /about/": () => (fails ? { status: 500, json: { code: "x", detail: "x" } } : { json: FULL }) });
  renderWith(<Legal page="terms" />);
  const retry = await screen.findByRole("button", { name: /Retry/ });
  fails = false;
  fireEvent.click(retry);
  expect(await screen.findByText(/Ada Example/)).toBeInTheDocument();
});

// ---- where the links are ----

const links = () => screen.getAllByRole("link").map((a) => a.getAttribute("href"));

test("the sign-in page links both; creating an account says what is accepted", async () => {
  mockApi({ "GET /me": () => ({ json: meBody(null) }) });
  renderWith(<Login />);
  fireEvent.click(await screen.findByRole("button", { name: "Create account" }));
  const note = screen.getByTestId("accept-terms");
  expect(note).toHaveTextContent("By creating an account you accept the terms.");
  for (const a of within(note).getAllByRole("link")) expect(a).toHaveAttribute("target", "_blank"); // nothing typed is lost
  expect(links()).toEqual(expect.arrayContaining(["/privacy", "/terms"]));
  fireEvent.click(screen.getByRole("button", { name: "I already have an account" }));
  expect(screen.queryByTestId("accept-terms")).not.toBeInTheDocument();
  expect(within(screen.getByTestId("legal-links")).getAllByRole("link")).toHaveLength(2);
});

test("the join page and Account link both", async () => {
  mockApi({ "GET /me": () => ({ json: meBody(null) }), "GET /join/tok/": () => ({ json: { group_name: "Rome", currency: "EUR", member_names: ["Ann"], unclaimed_members: [] } }) });
  const { unmount } = render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/join/tok"]}>
        <Routes>
          <Route path="/join/:token" element={<Join />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByTestId("legal-links")).toBeInTheDocument();
  unmount();
  mockApi({ "GET ": () => ({ json: [] }), "GET /me": () => ({ json: meBody(profile({ must_confirm: false })) }) });
  renderWith(<Account />);
  expect(await screen.findByTestId("legal-links")).toBeInTheDocument();
});
