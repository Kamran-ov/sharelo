// Ticket 091: the group's type and a trip's details on the create form, on both layouts.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import App from "./App";
import { resetWidth, setWidth } from "./desktop/testing";
import { makeGroup, mockApi, renderWith, tree, type Call, type Routes } from "./desktop/testkit";

const ME = {
  authenticated: true,
  profile: { id: 1, email: "ann@example.com", display_name: "Ann", main_group_id: 1, email_verified: true, has_password: true, google_linked: false },
  guest_memberships: [],
  guest_refused: false,
  google_enabled: false,
  registration_open: true,
  can_register: true,
  email_enabled: true,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: null,
};
const NO_MAIN = { ...ME, profile: { ...ME.profile, main_group_id: null } };
const LIST = [{ id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false, kind: "home", member_count: 2, my_net_cents: 0, last_activity: null }];

const LAYOUTS = ["phone", "desktop"] as const;
type Layout = (typeof LAYOUTS)[number];
type Refusal = { code: string; detail?: string; data?: Record<string, unknown> };

/** Opens the form; `refuse` is asked at each request and null lets it through. */
async function open(layout: Layout, { me = ME, refuse = () => null }: { me?: unknown; refuse?: () => Refusal | null } = {}) {
  setWidth(layout === "desktop" ? 1440 : 390);
  const made = { ...makeGroup({ is_main: false, name: "Bali" }), id: 9 };
  const routes: Routes = {
    "GET /me": () => ({ json: me }),
    "GET /groups/": () => ({ json: LIST }),
    "GET /groups/9/": () => ({ json: made }),
    "GET /groups/9/expenses/": () => ({ json: { count: 0, page: 1, month_totals: {}, summary: { count: 0, total_cents: 0, our_share_cents: 0 }, results: [] } }),
    "GET /categories/": () => ({ json: tree }),
    "POST /groups/": () => {
      const no = refuse();
      return no ? { status: 400, json: { detail: "the server's words", ...no } } : { status: 201, json: made };
    },
  };
  const calls = mockApi(routes);
  renderWith(<App />, "/groups");
  fireEvent.click(await screen.findByRole("button", { name: "New group" }));
  const form = within(await screen.findByRole("dialog", { name: "New group" }));
  return { form, sent: () => calls.filter((c: Call) => c.method === "POST" && c.path === "/groups/").map((c) => c.body) };
}

type Form = Awaited<ReturnType<typeof open>>["form"];
const type = (form: Form, label: string, value: string) => fireEvent.change(form.getByLabelText(label), { target: { value } });
const create = (form: Form) => fireEvent.click(form.getByRole("button", { name: "Create group" }));
const TRIP_FIELDS = ["First day", "Last day", "Budget for everyone", "Budget for me"];
const shown = (form: Form) => TRIP_FIELDS.filter((l) => form.queryByLabelText(l) !== null);

function fillTrip(form: Form) {
  type(form, "Name", "Bali");
  type(form, "Group type", "trip");
  type(form, "First day", "2026-12-10");
  type(form, "Last day", "2026-12-19");
  type(form, "Budget for everyone", "1000");
  type(form, "Budget for me", "432.10");
}
const TRIP = {
  start_date: "2026-12-10",
  end_date: "2026-12-19",
  budgets: [
    { amount_cents: 100000, person: "group" },
    { amount_cents: 43210, person: "me", visible_to_others: false },
  ],
};

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

describe.each(LAYOUTS)("%s", (layout) => {
  test("test_another_type_sends_no_trip_values", async () => {
    // KEY 2, browser half.
    const { form, sent } = await open(layout);
    fillTrip(form);
    type(form, "Group type", "other");
    expect(shown(form)).toEqual([]);
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toEqual({ name: "Bali", currency: "EUR", kind: "other" });
  });

  test("back to Trip, the values are there and are sent", async () => {
    const { form, sent } = await open(layout);
    fillTrip(form);
    type(form, "Group type", "home");
    type(form, "Group type", "trip");
    expect(form.getByLabelText("First day")).toHaveValue("2026-12-10");
    expect(form.getByLabelText("Budget for me")).toHaveValue("432.10");
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toEqual({ name: "Bali", currency: "EUR", kind: "trip", trip: TRIP });
  });

  test("a trip without details sends its type only", async () => {
    const { form, sent } = await open(layout);
    type(form, "Name", "Bali");
    type(form, "Group type", "trip");
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toEqual({ name: "Bali", currency: "EUR", kind: "trip" });
  });

  test("an ordinary group's request is what it was before", async () => {
    const { form, sent } = await open(layout);
    expect(form.getByLabelText("Group type")).toHaveValue("other");
    expect(within(form.getByLabelText("Group type")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Home", "Trip", "Other"]);
    expect(shown(form)).toEqual([]);
    type(form, "Name", "Flat");
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toEqual({ name: "Flat", currency: "EUR" });
  });

  test("the type follows the main-group box until it is chosen", async () => {
    const { form, sent } = await open(layout, { me: NO_MAIN });
    const box = form.getByLabelText("Make this my main group");
    expect(form.getByLabelText("Group type")).toHaveValue("home");
    fireEvent.click(box);
    expect(form.getByLabelText("Group type")).toHaveValue("other");
    type(form, "Group type", "trip");
    fireEvent.click(box);
    expect(form.getByLabelText("Group type")).toHaveValue("trip");
    type(form, "Name", "Bali");
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]).toEqual({ name: "Bali", currency: "EUR", as_main: true, kind: "trip" });
  });

  test("Just me has one budget, and the one for everyone is not sent", async () => {
    const { form, sent } = await open(layout);
    fillTrip(form);
    fireEvent.click(form.getByRole("checkbox", { name: "Show it to everyone in this group" }));
    fireEvent.click(form.getByRole("button", { name: "Just me (personal tracker)" }));
    expect(form.queryByLabelText("Budget for everyone")).toBeNull();
    expect(form.queryByRole("checkbox", { name: "Show it to everyone in this group" })).toBeNull();
    expect(form.getByLabelText("Budget")).toHaveValue("432.10");
    fireEvent.click(form.getByRole("button", { name: "Shared" }));
    expect(form.getByLabelText("Budget for everyone")).toHaveValue("1000");
    fireEvent.click(form.getByRole("button", { name: "Just me (personal tracker)" }));
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]?.trip).toEqual({ ...TRIP, budgets: [TRIP.budgets[1]] });
  });

  test("the budgets are in the currency chosen above", async () => {
    const { form } = await open(layout);
    type(form, "Group type", "trip");
    expect(form.getByText("Budget for everyone (EUR)")).toBeInTheDocument();
    type(form, "Currency", "CHF");
    expect(form.getByText("Budget for everyone (CHF)")).toBeInTheDocument();
    expect(form.getByText("Budget for me (CHF)")).toBeInTheDocument();
  });

  test("a wrong value: the message is at its field, nothing is sent and nothing is lost", async () => {
    const { form, sent } = await open(layout);
    fillTrip(form);
    type(form, "Last day", "2026-12-09");
    create(form);
    expect(within(form.getByTestId("trip-field-end")).getByRole("alert")).toHaveTextContent("The trip ends before it starts.");
    expect(form.getAllByRole("alert")).toHaveLength(1);
    expect(form.getByLabelText("Last day")).toHaveAccessibleDescription("The trip ends before it starts.");
    expect(form.getByLabelText("Last day")).toBeInvalid();
    expect(form.getByLabelText("First day")).toBeValid();
    expect(form.getByLabelText("Name")).toHaveValue("Bali");
    expect(form.getByLabelText("Budget for everyone")).toHaveValue("1000");
    expect(sent()).toEqual([]);
    type(form, "Last day", "2026-12-19");
    expect(form.queryByRole("alert")).toBeNull();
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0]?.trip).toEqual(TRIP);
  });

  test("a wrong value under another type stops nothing", async () => {
    const { form, sent } = await open(layout);
    fillTrip(form);
    type(form, "Last day", "2026-12-09");
    type(form, "Group type", "other");
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(1));
  });

  test.each([
    ["invalid_amount", "me", "trip-field-mine", "trip-field-group"],
    ["not_personal", "group", "trip-field-group", "trip-field-mine"],
    ["budget_exists", "me", "trip-field-mine", "trip-field-group"],
  ])("the server refuses one budget (%s): the message is under that one", async (code, person, at, other) => {
    let refuse: Refusal | null = { code, data: { person } };
    const { form, sent } = await open(layout, { refuse: () => refuse });
    fillTrip(form);
    create(form);
    expect(await within(form.getByTestId(at)).findByRole("alert")).toBeInTheDocument();
    expect(within(form.getByTestId(other)).queryByRole("alert")).toBeNull();
    expect(form.getAllByRole("alert")).toHaveLength(1);
    expect(form.getByLabelText("Budget for me")).toHaveValue("432.10");
    refuse = null;
    await waitFor(() => expect(form.getByRole("button", { name: "Create group" })).toBeEnabled());
    create(form);
    await waitFor(() => expect(sent()).toHaveLength(2));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "New group" })).toBeNull());
  });

  test("a refused type stands at the type, and a refusal without a field at the bottom", async () => {
    let refuse: Refusal = { code: "invalid_kind" };
    const { form } = await open(layout, { refuse: () => refuse });
    fillTrip(form);
    create(form);
    expect(await form.findByRole("alert")).toHaveTextContent("the server's words");
    expect(form.getByLabelText("Group type")).toHaveAccessibleDescription("the server's words");
    refuse = { code: "limit_groups", detail: "You have created 100 groups, the most for one account." };
    await waitFor(() => expect(form.getByRole("button", { name: "Create group" })).toBeEnabled());
    create(form);
    expect(await form.findByText(refuse.detail!)).toBeInTheDocument();
    expect(form.getAllByRole("alert")).toHaveLength(1);
    expect(form.getByLabelText("Group type")).toBeValid();
    expect(form.getByLabelText("First day")).toHaveValue("2026-12-10");
  });
});
