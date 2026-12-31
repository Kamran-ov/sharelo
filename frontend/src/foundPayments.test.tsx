// Ticket 066: found and tracked payments on both layouts, over canned API answers.
import { upcoming } from "./lib/lookAhead.fixture";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes } from "react-router-dom";

import { FoundFailure } from "./components/FoundPayments";
import DesktopRecurring from "./desktop/screens/DesktopRecurring";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes as ApiRoutes } from "./desktop/testkit";
import { resetWidth, setWidth } from "./desktop/testing";
import { frequencyText, subscriptionLink } from "./lib/insights";
import { ruleBody } from "./lib/ruleBody";
import {
  amountText,
  BANK_WARNING,
  coveredText,
  dayText,
  draftRule,
  priceChangeText,
  reasonText,
  stoppedText,
  whenText,
  yearText,
  type PaymentSuggestion,
  type RuleDraft,
  type TrackedPayment,
} from "./lib/subscriptions";
import { PREF_LABELS } from "./pages/NotificationSettings";
import Recurring from "./pages/Recurring";
import { initialRuleValues } from "./pages/useRuleForm";
import type { Subscriptions } from "./pages/useSubscriptions";

const TODAY = "2026-11-28";
const group = makeGroup();

const draft = (over: Partial<RuleDraft> = {}): RuleDraft => ({
  description: "Netflix",
  amount_cents: 1199,
  payer: 1,
  split_type: "equal",
  split_params: {},
  category: 12,
  frequency: "monthly",
  day_of_month: 5,
  month: null,
  start_date: "2026-12-05",
  ...over,
});

const suggestion = (over: Partial<PaymentSuggestion> = {}): PaymentSuggestion =>
  ({
    label: "Netflix",
    expense: 90,
    frequency: "monthly",
    amount_cents: 1199,
    currency: "EUR",
    group_amount_cents: 1199,
    last_date: "2026-11-05",
    next_date: "2026-12-05",
    per_year_cents: 14388,
    count: 6,
    by_bank: false,
    default_action: "rule",
    reason: "",
    rule_draft: draft(),
    ...over,
  }) as PaymentSuggestion;

const tracked = (over: Partial<TrackedPayment> = {}): TrackedPayment =>
  ({
    id: 4,
    label: "Spotify",
    frequency: "monthly",
    amount_cents: 1399,
    currency: "EUR",
    group_amount_cents: 1399,
    last_date: "2026-11-05",
    next_date: "2026-12-05",
    per_year_cents: 16788,
    count: 6,
    by_bank: false,
    rule_draft: draft({ description: "Spotify", amount_cents: 1399 }),
    stopped: false,
    price_change: null,
    counted_by_rule: null,
    ...over,
  }) as TrackedPayment;

// ---- sentences ----

test("test_price_change_sentence", () => {
  const change = { old_cents: 1199, new_cents: 1399, since: "2026-11-05", per_year_cents: 2400 };
  expect(priceChangeText({ price_change: change, currency: "EUR" }, "EUR", TODAY)).toBe("11.99 → 13.99 since November, +24.00 a year");
  expect(priceChangeText({ price_change: { ...change, since: "2025-12-05" }, currency: "USD" }, "EUR", TODAY)).toBe("11.99 → 13.99 USD since December 2025, +24.00 USD a year");
  const lower = { old_cents: 1399, new_cents: 1199, since: "2026-11-05", per_year_cents: -2400 };
  expect(priceChangeText({ price_change: lower, currency: "EUR" }, "EUR", TODAY)).toBe("13.99 → 11.99 since November, −24.00 a year");
  expect(priceChangeText({ price_change: null, currency: "EUR" }, "EUR", TODAY)).toBeNull();
});

test("test_other_sentences", () => {
  expect(amountText(1234567, "EUR", "EUR")).toBe("12,345.67");
  expect(amountText(2000, "USD", "EUR")).toBe("20.00 USD");
  expect(dayText("2026-11-02", TODAY)).toBe("2 November");
  expect(dayText("2025-11-02", TODAY)).toBe("2 November 2025");
  expect(whenText(tracked({ frequency: "weekly" }), TODAY)).toBe("weekly · last 5 November · next 5 December");
  expect(whenText(tracked({ last_date: null, next_date: null }), TODAY)).toBe("monthly");
  expect(stoppedText(tracked(), TODAY)).toBeNull();
  expect(stoppedText(tracked({ stopped: true, last_date: "2026-11-02" }), TODAY)).toBe("Not seen since 2 November");
  expect(stoppedText(tracked({ stopped: true, last_date: null }), TODAY)).toBe("No payments found");
  expect(yearText(123400, 10283)).toBe("Subscriptions per year 1,234.00 · 102.83 a month");
  expect(coveredText(tracked({ counted_by_rule: { id: 1, description: "Apple", amount_cents: 299 } }))).toBe("Counted as your recurring rule Apple, 2.99");
  expect(coveredText(tracked())).toBeNull();
  expect(reasonText("", "EUR")).toBe("");
  expect(reasonText("bank", "EUR")).toBe(BANK_WARNING);
  expect(reasonText("weekly", "EUR")).toBe("Rules can be monthly or yearly.");
  expect(reasonText("foreign", "EUR")).toContain("The amount in EUR moves with the exchange rate");
});

test("test_insights_row_links_to_the_rule_or_the_tracked_payment", () => {
  expect(subscriptionLink({ group_id: 1, rule_id: 3 })).toBe("/g/1/recurring#rule-3");
  expect(subscriptionLink({ group_id: 1, tracked_id: 4 })).toBe("/g/1/recurring#sub-4");
  expect(["weekly", "monthly", "yearly"].map(frequencyText)).toEqual(["weekly", "monthly", "yearly"]);
});

test("test_notifications_have_a_switch_for_prices", () => {
  expect(PREF_LABELS).toContainEqual(["prices", "A subscription changes its price"]);
});

// ---- the draft as a request body ----

test("test_a_draft_saved_untouched_is_the_same_rule", () => {
  const ids = [1, 2];
  const bodyOf = (d: RuleDraft) => ruleBody(initialRuleValues(group, tree, draftRule(d)), ids, false, draftRule(d));
  for (const d of [
    draft(),
    draft({ split_type: "personal" }),
    draft({ split_type: "percentage", split_params: { basis_points: { "1": 6000, "2": 4000 } } }),
    // Neither has a button in the form: they travel as they came.
    draft({ split_type: "percentage", split_params: { basis_points: { "1": 3333, "2": 6667 } } }),
    draft({ split_type: "exact", split_params: { cents: { "1": 101, "2": 1098 } } }),
    draft({ frequency: "yearly", month: 3, day_of_month: 9 }),
  ]) {
    expect(bodyOf(d)).toEqual({ ...d, end_date: null });
  }
  expect(ruleBody(initialRuleValues(group, tree, draftRule(draft())), ids, true, draftRule(draft()))).not.toHaveProperty("split_type");
});

// ---- both pages ----

type State = { suggestions?: PaymentSuggestion[]; tracked?: TrackedPayment[]; dismissed?: { id: number; label: string }[] };

function routes(state: State, extra: ApiRoutes = {}): ApiRoutes {
  return {
    "GET /me": () => ({ json: {} }),
    "GET /categories/": () => ({ json: tree }),
    "GET /groups/1/recurring/status/": () => ({ json: { last_run_at: null } }),
    "GET /groups/1/recurring/": () => ({ json: [] }),
    "GET /groups/1/recurring/upcoming/": () => ({ json: upcoming({ total_cents: 0, rows: [] }) }),
    "GET /groups/1/analytics/": () => ({ json: { currency: "EUR", rows: [], total_cents: 123400, per_month_cents: 10283 } }),
    "GET /groups/1/subscriptions/": () => ({ json: { currency: "EUR", suggestions: [], tracked: [], dismissed: [], ...state } }),
    ...extra,
  };
}

function open(layout: "phone" | "desktop", state: State, extra: ApiRoutes = {}, hash = ""): Call[] {
  setWidth(layout === "desktop" ? 1440 : 390);
  const calls = mockApi(routes(state, extra));
  renderWith(
    <Routes>
      <Route path="/g/1" element={<Outlet context={group} />}>
        <Route path="recurring" element={layout === "desktop" ? <DesktopRecurring /> : <Recurring />} />
      </Route>
    </Routes>,
    `/g/1/recurring${hash}`,
  );
  return calls;
}

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

const LAYOUTS = ["phone", "desktop"] as const;
const FILLED = "bg-primary";

describe.each(LAYOUTS)("%s", (layout) => {
  test("test_the_suggested_action_is_the_filled_button_with_its_reason", async () => {
    open(layout, { suggestions: [suggestion(), suggestion({ label: "Gym", expense: 91, by_bank: true, default_action: "track", reason: "bank" })] });
    expect(await screen.findByRole("button", { name: "Create recurring rule for Netflix" })).toHaveClass(FILLED);
    expect(screen.getByRole("button", { name: "Only track Netflix" })).not.toHaveClass(FILLED);
    expect(screen.getByRole("button", { name: "Only track Gym" })).toHaveClass(FILLED);
    expect(screen.getByRole("button", { name: "Create recurring rule for Gym" })).not.toHaveClass(FILLED);
    expect(screen.getAllByTestId("track-reason").map((e) => e.textContent)).toEqual([BANK_WARNING]);
    expect(screen.getByTestId("subscriptions-year")).toHaveTextContent("Subscriptions per year 1,234.00 · 102.83 a month");
  });

  test("test_a_weekly_payment_offers_no_rule", async () => {
    open(layout, { suggestions: [suggestion({ label: "Cleaner", frequency: "weekly", rule_draft: null, default_action: "track", reason: "weekly" })] });
    expect(await screen.findByRole("button", { name: "Only track Cleaner" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Create recurring rule/ })).toBeNull();
    expect(screen.getByTestId("track-reason")).toHaveTextContent("Rules can be monthly or yearly.");
  });

  test("test_the_bank_warning_is_under_the_suggestion_and_in_the_rule_form", async () => {
    const calls = open(
      layout,
      { suggestions: [suggestion({ by_bank: true, default_action: "track", reason: "bank" }), suggestion({ label: "Plain", expense: 91, rule_draft: draft({ description: "Plain" }) })] },
      { "POST /groups/1/recurring/": () => ({ status: 201, json: {} }) },
    );
    expect(await screen.findByTestId("track-reason")).toHaveTextContent(BANK_WARNING);
    const form = () => screen.findByRole("dialog", { name: "New recurring expense" });

    // The companion first: without a bank import neither place warns.
    fireEvent.click(await screen.findByRole("button", { name: "Create recurring rule for Plain" }));
    expect(within(await form()).queryByTestId("bank-warning")).toBeNull();
    fireEvent.click(within(await form()).getByRole("button", { name: /Close/ }));

    fireEvent.click(screen.getByRole("button", { name: "Create recurring rule for Netflix" }));
    expect(within(await form()).getByTestId("bank-warning")).toHaveTextContent(BANK_WARNING);
    expect(within(await form()).getByLabelText("Description")).toHaveValue("Netflix");
    expect(within(await form()).getByTestId("preview")).toHaveTextContent("Next: 2026-12-05, 2027-01-05, 2027-02-05");
    expect(calls.some((c) => c.method === "POST")).toBe(false); // nothing is saved before Save
    fireEvent.click(within(await form()).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.path).toBe("/groups/1/recurring/");
    expect(post.body).toEqual({ ...draft(), end_date: null, from_suggestion: 90 });
  });

  test("test_answers_go_to_the_api_and_the_list_is_read_again", async () => {
    const calls = open(
      layout,
      { suggestions: [suggestion()], tracked: [tracked()], dismissed: [{ id: 8, label: "Gym" }] },
      {
        "POST /groups/1/subscriptions/": () => ({ status: 201, json: { id: 5, label: "x" } }),
        "DELETE /groups/1/subscriptions/8/": () => ({ status: 204 }),
      },
    );
    const sent = () => calls.filter((c) => c.method !== "GET").map((c) => [c.method, c.path, c.body]);
    const click = async (name: string) => {
      const button = await screen.findByRole("button", { name });
      await waitFor(() => expect(button).toBeEnabled());
      fireEvent.click(button);
    };
    await click("Only track Netflix");
    await click("Netflix is not recurring");
    await click("Stop tracking Spotify");
    expect(screen.getByText(/Stop tracking Spotify\? It moves to/)).toBeInTheDocument();
    await click("Stop");
    await click("Suggest Gym again");
    await waitFor(() => expect(sent()).toHaveLength(4));
    expect(sent()).toEqual([
      ["POST", "/groups/1/subscriptions/", { expense: 90, action: "track" }],
      ["POST", "/groups/1/subscriptions/", { expense: 90, action: "dismiss" }],
      ["POST", "/groups/1/subscriptions/4/dismiss", null],
      ["DELETE", "/groups/1/subscriptions/8/", null],
    ]);
    await waitFor(() => expect(calls.filter((c) => c.method === "GET" && c.path === "/groups/1/subscriptions/")).toHaveLength(5));
  });

  test("test_a_refused_answer_is_shown_on_its_row", async () => {
    open(layout, { suggestions: [suggestion()] }, { "POST /groups/1/subscriptions/": () => ({ status: 409, json: { code: "suggestion_gone", detail: "this suggestion is no longer there" } }) });
    fireEvent.click(await screen.findByRole("button", { name: "Only track Netflix" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("this suggestion is no longer there");
  });

  test("test_a_failed_read_keeps_the_rules_on_the_page", async () => {
    let ok = false;
    const rent = { id: 3, ...draft({ description: "Rent", amount_cents: 95000 }), next_date: "2099-01-05", end_date: null, paused: false };
    open(layout, {}, {
      "GET /groups/1/recurring/": () => ({ json: [rent] }),
      "GET /groups/1/subscriptions/": () => (ok ? { json: { currency: "EUR", suggestions: [suggestion()], tracked: [], dismissed: [] } } : { status: 500, json: {} }),
    });
    expect(await screen.findByText("Could not load found payments.")).toBeInTheDocument();
    expect(await screen.findByText("Rent")).toBeInTheDocument();
    ok = true;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: "Only track Netflix" })).toBeInTheDocument();
    expect(screen.queryByText("Could not load found payments.")).toBeNull();
  });

  test("test_a_tracked_row_shows_what_is_worth_knowing", async () => {
    open(
      layout,
      {
        tracked: [
          tracked({ price_change: { old_cents: 1199, new_cents: 1399, since: "2020-11-05", per_year_cents: 2400 } }),
          tracked({ id: 5, label: "Paper", stopped: true, last_date: "2020-11-02" }),
          tracked({ id: 6, label: "Apple", counted_by_rule: { id: 1, description: "Apple", amount_cents: 299 } }),
        ],
      },
      {},
      "#sub-5",
    );
    expect(await screen.findByTestId("price-change")).toHaveTextContent("11.99 → 13.99 since November 2020, +24.00 a year");
    expect(screen.getByTestId("stopped")).toHaveTextContent("Not seen since 2 November 2020. Not in the yearly total.");
    expect(screen.getByTestId("covered")).toHaveTextContent("Counted as your recurring rule Apple, 2.99");
    const paper = document.getElementById("sub-5")!.closest(layout === "desktop" ? "tr" : "li")!;
    expect(paper).not.toHaveTextContent("167.88"); // what a stopped payment cost is no yearly cost
    expect(paper).not.toHaveTextContent("5 December");
    // A rule can take the place of the first only: one stopped, one already has a rule.
    expect(screen.getAllByRole("button", { name: /Create recurring rule/ }).map((b) => b.getAttribute("aria-label"))).toEqual(["Create recurring rule for Spotify"]);
    expect(document.getElementById("sub-5")).toHaveAttribute("data-highlight", "true");
    expect(document.getElementById("sub-4")).toHaveAttribute("data-highlight", "false");
  });

  test("test_nothing_found_adds_nothing_to_the_page", async () => {
    open(layout, {});
    expect(await screen.findByTestId("subscriptions-year")).toBeInTheDocument();
    for (const text of ["Found in your expenses", "Tracked", "Recurring rules"]) expect(screen.queryByText(text)).toBeNull();
    expect(screen.queryByTestId("not-recurring")).toBeNull();
  });
});

test("test_phone_shows_three_suggestions_then_all", async () => {
  open("phone", { suggestions: [1, 2, 3, 4, 5].map((n) => suggestion({ label: `Shop ${n}`, expense: n })) });
  await waitFor(() => expect(screen.getAllByTestId("found-row")).toHaveLength(3));
  fireEvent.click(screen.getByRole("button", { name: "Show all 5" }));
  expect(screen.getAllByTestId("found-row")).toHaveLength(5);
});

test("test_an_error_whose_row_is_gone_is_still_shown", () => {
  const subs = (key: string) =>
    ({
      found: { data: { currency: "EUR", suggestions: [suggestion()], tracked: [], dismissed: [] }, isError: false },
      total: { isError: false },
      error: { key, text: "this suggestion is no longer there" },
    }) as unknown as Subscriptions;
  render(<FoundFailure subs={subs("s1")} />);
  expect(screen.getByRole("alert")).toHaveTextContent("no longer there");
  cleanup();
  render(<FoundFailure subs={subs("s90")} />); // its own row shows it
  expect(screen.queryByRole("alert")).toBeNull();
});
