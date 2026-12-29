import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import type { GroupDetail, Me, Transfer } from "./api";
import PaymentDetails, { WHO_SEES_THEM } from "./components/PaymentDetails";
import { PayQuestions } from "./components/PayQuestion";
import DesktopBalances from "./desktop/screens/DesktopBalances";
import { noAnswer, serverAnswered } from "./lib/connection";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import { canPay, canRemind, groupedIban, qrPath, reminderText, type PayOut } from "./lib/pay";
import { ASK_FOR_MS, askLater, forgetPayQuestions, reopenForTests, type PayQuestion } from "./lib/payQuestion";
import { forgetThisPerson } from "./lib/push";
import Balances from "./pages/Balances";
import { PREF_LABELS } from "./pages/NotificationSettings";

vi.mock("./lib/summaryImage", () => ({ renderSummaryPng: vi.fn(async () => new Blob(["png"])) }));
vi.mock("./components/GoogleButton", () => ({
  default: ({ onCredential }: { onCredential: (t: string) => void }) => <button onClick={() => onCredential("google-token")}>Google</button>,
}));

const group = {
  id: 7,
  name: "Rome trip",
  currency: "EUR",
  my_member_id: 2,
  members: [
    { id: 1, display_name: "Joris", profile_id: 11 },
    { id: 2, display_name: "Bea", profile_id: 12 },
    { id: 3, display_name: "Gus", profile_id: null },
  ],
} as unknown as GroupDetail;

const me = (over: object = {}) =>
  ({ authenticated: true, profile: { id: 12, email: "b@example.com", has_password: true }, guest_memberships: [], email_enabled: true, google_enabled: true, ...over }) as unknown as Me;

const row = (from: number, to: number, toProfile: number | null, cents = 3420): Transfer =>
  ({ from_member: from, to_member: to, amount_cents: cents, can_move_to_home: false, to_profile: toProfile }) as Transfer;
const MINE = row(2, 1, 11);
const TO_ME = row(1, 2, 12);

const balances = (...transfers: Transfer[]) => ({ currency: "EUR", nets: {}, transfers, members: [1, 2, 3].map((member_id) => ({ member_id, paid: 0, owed_share: 0, net: 0 })) });

const SECRET = { revolut: "zqxrevtag7", iban: "NL91ABNA0417164300", holder: "Zqxholder" };
const payOut = (over: Partial<PayOut> = {}): PayOut => ({
  to_member: 1,
  name: "Joris",
  amount_cents: 3420,
  currency: "EUR",
  after: 5,
  services: [
    { service: "revolut", name: SECRET.revolut, url: null, amount_in_link: false },
    { service: "paypal", name: "joris", url: "https://paypal.me/joris/34.20EUR", amount_in_link: true },
  ],
  bank: { iban: SECRET.iban, holder: SECRET.holder, reference: "Sharelo: Rome trip", qr: ["101", "010", "110"] },
  ...over,
});
const SETTLED = { id: 9, from_member: 2, to_member: 1, amount_cents: 3420, date: "2026-12-29", notes: "", twin: null };

interface Call {
  method: string;
  path: string;
  body: Record<string, unknown> | null;
}
type Answer = { status?: number; json?: unknown };

function mockApi(routes: Record<string, (call: Call) => Answer | Promise<Answer>>, who = me()) {
  const calls: Call[] = [];
  const all: typeof routes = { "GET /me": () => ({ json: who }), "GET /groups/7/settlements/": () => ({ json: [] }), "GET /health": () => ({ json: {} }), ...routes };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const call: Call = { method: init?.method ?? "GET", path, body: init?.body ? JSON.parse(init.body as string) : null };
      calls.push(call);
      const key = Object.keys(all).find((k) => `${call.method} ${path}` === k);
      const res = key ? await all[key](call) : { status: 404, json: { code: "not_found", detail: `no route ${path}` } };
      return new Response(JSON.stringify(res.json ?? {}), { status: res.status ?? 200 });
    }),
  );
  return calls;
}

const refuse = (code: string, text: string, status = 409) => ({ status, json: { code, detail: `${code}: ${text}` } });

function open(page: React.ReactNode, at = "/g/7/balances") {
  document.cookie = "csrftoken=tok";
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <PayQuestions />
        <Routes>
          <Route path="/g/:id" element={<Outlet context={group} />}>
            <Route path="balances" element={page} />
            <Route path="expenses" element={<p>Expenses page</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const writeText = vi.fn(async () => undefined);
beforeEach(() => {
  localStorage.clear();
  forgetPayQuestions();
  reopenForTests();
  serverAnswered();
  writeText.mockReset();
  writeText.mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
});
afterEach(() => {
  setStoreForTests(null);
  vi.unstubAllGlobals();
});

const question = (over: Partial<PayQuestion> = {}): PayQuestion => ({
  profile: 12,
  groupId: 7,
  groupName: "Rome trip",
  from: 2,
  to: 1,
  name: "Joris",
  cents: 3420,
  currency: "EUR",
  after: 5,
  date: "2026-12-29",
  at: Date.now(),
  ...over,
});
const QUESTION = "Did you pay 34.20 EUR to Joris?";

test("test_pay_is_for_my_debt_to_an_account_and_remind_for_what_i_am_owed", () => {
  expect([MINE, row(2, 3, null), TO_ME, row(1, 3, null)].map((t) => [canPay(t, 2), canRemind(t, 2)])).toEqual([
    [true, false],
    [false, false],
    [false, true],
    [false, false],
  ]);
});

test("test_texts", () => {
  expect(reminderText("Joris", 123450, "EUR", "Rome trip")).toBe('Hi Joris, a friendly reminder: 1,234.50 EUR to me is still open in "Rome trip". Thanks!');
  expect(groupedIban("NL91ABNA0417164300")).toBe("NL91 ABNA 0417 1643 00");
  expect(qrPath(["101", "010", "110"])).toBe("M0 0h1v1h-1zM2 0h1v1h-1zM1 1h1v1h-1zM0 2h2v1h-2z");
  expect(PREF_LABELS).toContainEqual(["reminders", "Somebody reminds me of an open payment"]);
});

describe.each([
  ["phone", <Balances key="p" />, "Pay"],
  ["desktop", <DesktopBalances key="d" />, "Pay Joris"],
])("%s", (_, page, payName) => {
  test("test_opening_a_link_sends_nothing_and_yes_records", async () => {
    const calls = mockApi({
      "GET /groups/7/balances/": () => ({ json: balances(MINE) }),
      "GET /groups/7/pay/1/": () => ({ json: payOut() }),
      "POST /groups/7/pay/1/paid": () => ({ status: 201, json: SETTLED }),
    });
    open(page);
    fireEvent.click(await screen.findByRole("button", { name: payName }));
    const link = await screen.findByRole("link", { name: "Open PayPal" });
    expect(link).toHaveAttribute("href", "https://paypal.me/joris/34.20EUR");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link).toHaveAttribute("target", "_blank");
    expect(screen.queryByText(QUESTION)).toBeNull();
    fireEvent.click(link);
    expect(await screen.findByText(QUESTION)).toBeVisible();
    expect(calls.filter((c) => c.method !== "GET")).toEqual([]);

    fireEvent.click(screen.getByRole("button", { name: "Yes, record it" }));
    expect(await screen.findByText("Payment recorded")).toBeVisible();
    const sent = calls.filter((c) => c.method === "POST");
    expect(sent).toHaveLength(1);
    expect(sent[0].body).toMatchObject({ amount_cents: 3420, after: 5 });
    expect(screen.getByRole("button", { name: "Undo" })).toBeVisible();
    expect(localStorage.getItem("sharelo.payQuestions")).toBeNull();
  });

  test("test_no_records_nothing_and_asks_no_more", async () => {
    const calls = mockApi({ "GET /groups/7/balances/": () => ({ json: balances(MINE) }), "GET /groups/7/pay/1/": () => ({ json: payOut() }) });
    open(page);
    fireEvent.click(await screen.findByRole("button", { name: payName }));
    fireEvent.click(await screen.findByRole("button", { name: "Copy Revolut name" }));
    expect(writeText).toHaveBeenCalledWith(SECRET.revolut);
    fireEvent.click(await screen.findByRole("button", { name: "No" }));
    await waitFor(() => expect(screen.queryByTestId("pay")).toBeNull());
    expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
    reopenForTests();
    expect(localStorage.getItem("sharelo.payQuestions")).toBeNull();
  });

  test("test_another_amount_opens_the_settle_form", async () => {
    mockApi({ "GET /groups/7/balances/": () => ({ json: balances(MINE) }), "GET /groups/7/pay/1/": () => ({ json: payOut() }) });
    open(page);
    fireEvent.click(await screen.findByRole("button", { name: payName }));
    fireEvent.click(await screen.findByRole("button", { name: "Copy IBAN" }));
    expect(writeText).toHaveBeenCalledWith(SECRET.iban);
    fireEvent.click(await screen.findByRole("button", { name: "I paid another amount" }));
    const form = await screen.findByRole("dialog", { name: "Settle up" });
    expect(within(form).getByLabelText(/Amount/)).toHaveValue("34.20");
  });
});

test("test_the_question_survives_a_restart_on_any_page", async () => {
  askLater(question());
  reopenForTests();
  const calls = mockApi({ "POST /groups/7/pay/1/paid": () => ({ status: 200, json: SETTLED }) });
  open(null, "/g/7/expenses");
  expect(await screen.findByText(QUESTION)).toBeVisible();
  const yes = screen.getByRole("button", { name: "Yes, record it" });
  fireEvent.click(yes);
  fireEvent.click(yes);
  expect(await screen.findByText("Payment recorded")).toBeVisible();
  expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([{ amount_cents: 3420, after: 5, date: "2026-12-29" }]);
});

test("test_closing_is_not_an_answer", async () => {
  askLater(question());
  reopenForTests();
  mockApi({});
  const first = open(null, "/g/7/expenses");
  fireEvent.click(await screen.findByRole("button", { name: "Ask me later" }));
  expect(screen.queryByText(QUESTION)).toBeNull();
  first.unmount();
  reopenForTests();
  open(null, "/g/7/expenses");
  expect(await screen.findByText(QUESTION)).toBeVisible();
});

test.each([
  ["somebody else's", question({ profile: 99 }), me(), false],
  ["my guest name's", question({ profile: null }), me({ authenticated: false, profile: null, guest_memberships: [2] }), true],
  ["another guest's", question({ profile: null }), me({ authenticated: false, profile: null, guest_memberships: [3] }), false],
  ["almost a week old", question({ at: Date.now() - ASK_FOR_MS + 60_000 }), me(), true],
  ["over a week old", question({ at: Date.now() - ASK_FOR_MS - 1 }), me(), false],
])("test_whose_question_and_how_old: %s", async (_, q, who, asked) => {
  askLater(q);
  reopenForTests();
  mockApi({}, who);
  open(null, "/g/7/expenses");
  await screen.findByText("Expenses page");
  if (asked) expect(await screen.findByText(QUESTION)).toBeVisible();
  else {
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText(QUESTION)).toBeNull();
  }
});

test("test_signing_out_forgets_the_question", async () => {
  askLater(question());
  await forgetThisPerson();
  expect(localStorage.getItem("sharelo.payQuestions")).toBeNull();
});

test("test_an_answer_in_another_tab_ends_it_here", async () => {
  askLater(question());
  reopenForTests();
  mockApi({});
  open(null, "/g/7/expenses");
  await screen.findByText(QUESTION);
  localStorage.removeItem("sharelo.payQuestions");
  window.dispatchEvent(new StorageEvent("storage", { key: "sharelo.payQuestions" }));
  await waitFor(() => expect(screen.queryByText(QUESTION)).toBeNull());
});

test.each([
  ["payment_recorded_meanwhile", "A payment of 34.20 to Joris was recorded on 29 Dec."],
  ["payment_amount_differs", "This payment was recorded with 30.00."],
  ["payment_undone", "This payment was recorded and taken back."],
])("test_a_late_yes_says_why_and_offers_the_form: %s", async (code, text) => {
  askLater(question());
  reopenForTests();
  mockApi({ "GET /groups/7/balances/": () => ({ json: balances(MINE) }), "POST /groups/7/pay/1/paid": () => refuse(code, text) });
  open(<Balances />, "/g/7/expenses");
  fireEvent.click(await screen.findByRole("button", { name: "Yes, record it" }));
  expect(await screen.findByText(text)).toBeVisible();
  expect(localStorage.getItem("sharelo.payQuestions")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Record another" }));
  const form = await screen.findByRole("dialog", { name: "Settle up" }); // on Balances, from another page
  expect(within(form).getByLabelText(/Amount/)).toHaveValue("34.20");
});

test("test_a_failed_yes_can_be_tried_again", async () => {
  askLater(question());
  reopenForTests();
  let n = 0;
  mockApi({ "POST /groups/7/pay/1/paid": () => (n++ === 0 ? { status: 500, json: { code: "oops", detail: "broken" } } : { status: 201, json: SETTLED }) });
  open(null, "/g/7/expenses");
  fireEvent.click(await screen.findByRole("button", { name: "Yes, record it" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("broken");
  expect(localStorage.getItem("sharelo.payQuestions")).not.toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Yes, record it" }));
  expect(await screen.findByText("Payment recorded")).toBeVisible();
});

test("test_offline_yes_is_off_and_says_why", async () => {
  askLater(question());
  reopenForTests();
  mockApi({});
  open(null, "/g/7/expenses");
  await screen.findByText(QUESTION);
  noAnswer();
  noAnswer();
  await waitFor(() => expect(screen.getByRole("button", { name: "Yes, record it" })).toBeDisabled());
  expect(screen.getByRole("alert")).toHaveTextContent("This needs internet.");
  expect(screen.getByRole("button", { name: "No" })).toBeEnabled();
});

test("test_payment_details_are_not_kept_on_the_device", async () => {
  const store = new MemoryStore();
  setStoreForTests(store);
  mockApi({ "GET /groups/7/balances/": () => ({ json: balances(MINE) }), "GET /groups/7/pay/1/": () => ({ json: payOut() }) });
  open(<Balances />);
  fireEvent.click(await screen.findByRole("button", { name: "Pay" }));
  fireEvent.click(await screen.findByRole("button", { name: "Show QR code" }));
  expect(screen.getByRole("img", { name: "Payment code for 34.20 EUR to Zqxholder" })).toBeVisible();
  await waitFor(() => expect(store.reads.has("/groups/7/balances/")).toBe(true)); // the store does work
  const kept = JSON.stringify([...store.reads.values()]) + JSON.stringify({ ...localStorage });
  expect(kept).toContain("Joris"); // the question
  for (const s of Object.values(SECRET)) expect(kept).not.toContain(s);
});

test("test_copying_refused_leaves_the_text_to_copy_by_hand", async () => {
  writeText.mockRejectedValue(new Error("no"));
  mockApi({ "GET /groups/7/balances/": () => ({ json: balances(MINE) }), "GET /groups/7/pay/1/": () => ({ json: payOut() }) });
  open(<Balances />);
  fireEvent.click(await screen.findByRole("button", { name: "Pay" }));
  fireEvent.click(await screen.findByRole("button", { name: "Copy Amount" }));
  expect(await screen.findByText("Copying is not allowed here. The text is selected.")).toBeVisible();
});

test("test_an_amount_that_is_not_in_the_link_is_copied", async () => {
  const link = { service: "paypal", name: "joris", url: "https://paypal.me/joris", amount_in_link: false } as const;
  mockApi({
    "GET /groups/7/balances/": () => ({ json: balances(MINE) }),
    "GET /groups/7/pay/1/": () => ({ json: payOut({ amount_cents: 123450, currency: "HUF", services: [link], bank: null }) }),
  });
  open(<Balances />);
  fireEvent.click(await screen.findByRole("button", { name: "Pay" }));
  fireEvent.click(await screen.findByRole("link", { name: "Open PayPal" }));
  expect(writeText).toHaveBeenCalledWith("1234.50");
});

test("test_without_details_and_without_a_debt", async () => {
  let answer: Answer = { json: payOut({ services: [], bank: null }) };
  mockApi({ "GET /groups/7/balances/": () => ({ json: balances(MINE) }), "GET /groups/7/pay/1/": () => answer });
  open(<Balances />);
  fireEvent.click(await screen.findByRole("button", { name: "Pay" }));
  expect(await screen.findByText(/Joris has not added payment details/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "I have paid" }));
  expect(await screen.findByText(QUESTION)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  answer = refuse("no_debt", "You don't owe Joris anything in this group.", 400);
  fireEvent.click(await screen.findByRole("button", { name: "Pay" }));
  expect(await screen.findByText("You don't owe Joris anything in this group.")).toBeVisible();
});

// ---- Remind ----

async function openRemind(answers: Answer[], t = TO_ME) {
  const calls = mockApi({ "GET /groups/7/balances/": () => ({ json: balances(t) }), "POST /groups/7/members/1/remind": () => answers.shift()! });
  open(<Balances />);
  fireEvent.click(await screen.findByRole("button", { name: "Remind" }));
  await screen.findByTestId("remind");
  return calls;
}

test("test_a_reminder_is_shared_as_it_was_edited", async () => {
  await openRemind([]);
  const text = screen.getByLabelText("Message");
  expect(text).toHaveValue(reminderText("Joris", 3420, "EUR", "Rome trip"));
  fireEvent.change(text, { target: { value: "Hey, 34.20?" } });
  fireEvent.click(screen.getByRole("button", { name: "Share message" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith("Hey, 34.20?"));
  expect(await screen.findByText("Copied. Paste it into a message.")).toBeVisible();
});

test("test_what_became_of_the_notification", async () => {
  await openRemind([{ json: { sent: false } }, refuse("reminded_recently", "Joris was already reminded on 27 Dec."), { json: { sent: true } }]);
  const send = () => fireEvent.click(screen.getByRole("button", { name: "Send a notification" }));
  send();
  expect(await screen.findByText("Joris did not get a notification. Share the text instead.")).toBeVisible();
  send();
  expect(await screen.findByRole("alert")).toHaveTextContent(/^Joris was already reminded on 27 Dec\.$/);
  send();
  expect(await screen.findByText("Sent to Joris.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Send a notification" })).toBeDisabled();
});

test("test_somebody_without_an_account_gets_the_text_only", async () => {
  await openRemind([], row(3, 2, 12));
  expect(screen.getByRole("button", { name: "Share message" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Send a notification" })).toBeNull();
});

// ---- my payment details ----

const EMPTY = { revolut: "", wise: "", paypal: "", iban: "", iban_holder: "" };

test("test_only_what_changed_is_sent_with_the_password", async () => {
  const calls = mockApi({
    "GET /account/payment-details": () => ({ json: { ...EMPTY, revolut: "bea7" } }),
    "PATCH /account/payment-details": (c) => {
      const { password, ...sent } = c.body as Record<string, string>;
      if (password !== "right") return refuse("wrong_password", "That is not your current password.", 400);
      return { json: { ...EMPTY, revolut: "bea7", ...sent, iban: "NL91ABNA0417164300" } };
    },
  });
  open(<PaymentDetails profile={me().profile!} />);
  expect(await screen.findByText(WHO_SEES_THEM)).toBeVisible();
  expect(await screen.findByTestId("pay-detail-revolut")).toHaveValue("bea7");
  expect(screen.queryByTestId("pay-detail-password")).toBeNull(); // nothing to save yet
  fireEvent.change(screen.getByTestId("pay-detail-iban"), { target: { value: "nl91abna0417164300" } });
  fireEvent.change(screen.getByTestId("pay-detail-iban_holder"), { target: { value: "Bea" } });
  fireEvent.change(screen.getByTestId("pay-detail-password"), { target: { value: "wrong" } });
  fireEvent.click(screen.getByRole("button", { name: "Save payment details" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/^That is not your current password\.$/);
  expect(screen.getByTestId("pay-detail-iban")).toHaveValue("nl91abna0417164300"); // nothing typed is lost
  fireEvent.change(screen.getByTestId("pay-detail-password"), { target: { value: "right" } });
  fireEvent.click(screen.getByRole("button", { name: "Save payment details" }));
  expect(await screen.findByText("Saved. We sent an email about it to b@example.com.")).toBeVisible();
  expect(screen.getByTestId("pay-detail-iban")).toHaveValue("NL91 ABNA 0417 1643 00");
  expect(calls.filter((c) => c.method === "PATCH")[1].body).toEqual({ iban: "nl91abna0417164300", iban_holder: "Bea", password: "right" });
});

test("test_an_account_with_google_confirms_with_google", async () => {
  const profile = { ...me().profile!, has_password: false };
  const calls = mockApi({
    "GET /account/payment-details": () => ({ json: EMPTY }),
    "PATCH /account/payment-details": () => ({ json: { ...EMPTY, wise: "bea8" } }),
  });
  open(<PaymentDetails profile={profile} />);
  fireEvent.change(await screen.findByTestId("pay-detail-wise"), { target: { value: "bea8" } });
  expect(screen.queryByTestId("pay-detail-password")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Google" }));
  await screen.findByTestId("payment-details-saved");
  expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ wise: "bea8", id_token: "google-token" });
});
