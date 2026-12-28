// Ticket 067: Replace link and End access in both settings layouts, and keepThisDevice.
import { QueryClientProvider, QueryClient, useQuery } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import { api, type GroupDetail } from "./api";
import { makeGroup, mockApi, type Routes as Canned } from "./desktop/testkit";
import { PausedRulesCard } from "./components/PausedRules";
import { MembersSection } from "./desktop/settings/MembersSection";
import { MemoryStore, setStoreForTests } from "./lib/deviceStore";
import { clearDevice, load, type Waiting } from "./lib/outbox";
import { keepThisDevice } from "./lib/push";
import { groupKey } from "./pages/GroupShell";
import Settings from "./pages/Settings";

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "serviceWorker");
});

const PROFILE = { id: 1, display_name: "Ann", email: "a@x.it", main_group_id: 9, email_verified: true, has_password: true, google_linked: false };
const person = (id: number, display_name: string, status: string, can_end_access = false) => ({ id, display_name, profile_id: null, is_guest: true, status, color_slot: id, can_end_access });
const before = makeGroup({
  share_token: "old-token",
  members: [person(1, "Ann", "joined"), person(2, "Bea", "joined"), person(3, "Gil", "guest", true), person(4, "Pia", "unclaimed")] as GroupDetail["members"],
});
const after = makeGroup({ ...before, share_token: "newest-token", members: before.members.map((m) => (m.id === 3 ? { ...m, status: "ended" as const, can_end_access: false } : m)) });

function Live({ children }: { children: (g: GroupDetail) => ReactNode }) {
  const { data } = useQuery({ queryKey: groupKey("1"), queryFn: () => api<GroupDetail>("GET", "/groups/1/"), staleTime: Infinity });
  return data ? <>{children(data)}</> : null;
}

function open(layout: "phone" | "desktop", routes: Canned = {}, profile: object | null = PROFILE) {
  const calls = mockApi({
    // The longest prefix wins: everything else Settings reads about the group is empty.
    "GET /groups/1/": (c) => ({ json: c.path === "/groups/1/" ? before : c.path.includes("category-defaults") ? {} : c.path.includes("recurring/status") ? { last_run_at: null } : [] }),
    "GET /me": () => ({ json: { authenticated: profile !== null, profile, guest_memberships: [], guest_refused: [], email_enabled: true } }),
    "GET ": () => ({ json: [] }),
    "POST /groups/1/share-link": () => ({ json: { share_token: "new-token" } }),
    "POST /groups/1/members/3/end-access": () => ({ json: after }),
    ...routes,
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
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
        </Live>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

const posts = (calls: { method: string; path: string }[]) => calls.filter((c) => c.method === "POST").map((c) => c.path);

describe.each([
  ["phone", "dialog", "access ended"],
  ["desktop", "alertdialog", "Access ended"],
] as const)("%s", (layout, role, ended) => {
  test("test_replace_link_asks_first_and_shows_the_new_one", async () => {
    const calls = open(layout);
    fireEvent.click(await screen.findByRole("button", { name: "Replace link" }));
    const question = screen.getByRole(role, { name: "Replace the share link?" });
    expect(question).toHaveTextContent("The old link stops working. People already in the group stay.");
    expect(posts(calls)).toEqual([]);
    fireEvent.click(within(question).getByRole("button", { name: "Replace link" }));
    await waitFor(() => expect(screen.getByTestId("share-url")).toHaveTextContent("/join/new-token"));
    expect(screen.queryByRole(role)).toBeNull();
    expect(posts(calls)).toEqual(["/groups/1/share-link"]);
  });

  test("test_cancel_changes_nothing", async () => {
    const calls = open(layout);
    fireEvent.click(await screen.findByRole("button", { name: "Replace link" }));
    fireEvent.click(within(screen.getByRole(role)).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole(role)).toBeNull();
    expect(posts(calls)).toEqual([]);
  });

  test("test_end_access_only_where_the_server_allows_it_and_the_name_stays_marked", async () => {
    const calls = open(layout);
    const button = await screen.findByRole("button", { name: "End access of Gil" });
    expect(screen.getAllByRole("button", { name: /^End access of/ })).toHaveLength(1);
    fireEvent.click(button);
    const question = screen.getByRole(role, { name: "End Gil's access?" });
    expect(question).toHaveTextContent("Gil will no longer see this group. Their name, expenses and balance stay. The share link changes too");
    fireEvent.click(within(question).getByRole("button", { name: "End access" }));
    expect(await screen.findByText(new RegExp(ended))).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^End access of/ })).toBeNull();
    expect(screen.getByTestId("share-url")).toHaveTextContent("/join/newest-token");
    expect(posts(calls)).toEqual(["/groups/1/members/3/end-access"]);
  });

  test("test_a_refusal_is_shown_in_the_question", async () => {
    open(layout, { "POST /groups/1/members/3/end-access": () => ({ status: 403, json: { code: "joined_earlier", detail: "only someone who joined earlier can do this" } }) });
    fireEvent.click(await screen.findByRole("button", { name: "End access of Gil" }));
    const question = screen.getByRole(role);
    fireEvent.click(within(question).getByRole("button", { name: "End access" }));
    expect(await within(question).findByText(/only someone who joined earlier/)).toBeInTheDocument();
  });

  test("test_an_ended_name_can_be_given_back_after_a_question", async () => {
    const back = { ...after, members: after.members.map((m) => (m.id === 3 ? { ...m, status: "unclaimed" as const, can_restore_access: false } : m)) };
    const gone = { ...after, members: after.members.map((m) => ({ ...m, can_restore_access: m.id === 3 })) };
    const calls = open(layout, { "GET /groups/1/": (c) => ({ json: c.path === "/groups/1/" ? gone : c.path.includes("category-defaults") ? {} : c.path.includes("recurring/status") ? { last_run_at: null } : [] }), "POST /groups/1/members/3/restore-access": () => ({ json: back }) });
    fireEvent.click(await screen.findByRole("button", { name: "Give Gil access again" }));
    const question = screen.getByRole(role, { name: "Give Gil access again?" });
    expect(question).toHaveTextContent("Until then, anyone with the link can take it. New equal splits include Gil from now on.");
    expect(posts(calls)).toEqual([]);
    fireEvent.click(within(question).getByRole("button", { name: "Give access again" }));
    await waitFor(() => expect(screen.queryByRole(role)).toBeNull());
    expect(posts(calls)).toEqual(["/groups/1/members/3/restore-access"]);
    expect(screen.queryByRole("button", { name: /access again/ })).toBeNull();
  });

  test("test_leaving_asks_again_with_the_open_balance", async () => {
    const calls = open(layout, {
      "POST /groups/1/leave": (c) => (c.body?.accept_open_balance ? { json: { left: true } } : { status: 409, json: { code: "open_balance", detail: "", data: { net_cents: -1200 } } }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Leave group" }));
    let question = screen.getByRole(role, { name: "Leave Home?" });
    expect(question).toHaveTextContent("Home stays empty until you choose another one");
    expect(question).not.toHaveTextContent("owe");
    fireEvent.click(within(question).getByRole("button", { name: "Leave group" }));
    const anyway = await screen.findByRole("button", { name: "Leave anyway" });
    question = screen.getByRole(role);
    expect(question).toHaveTextContent("You still owe 12.00 EUR. The balance stays in the group and can still be settled.");
    fireEvent.click(anyway);
    await waitFor(() => expect(calls.filter((c) => c.path === "/groups/1/leave").map((c) => c.body)).toEqual([{ accept_open_balance: false }, { accept_open_balance: true }]));
  });

  test("test_leaving_waits_for_expenses_that_are_not_sent", async () => {
    const store = new MemoryStore();
    setStoreForTests(store);
    try {
      const row = { v: 1, createdAt: 1, id: "a", groupId: 1, groupName: "Home", owner: 1, memberId: 1, memberIds: [1, 2], values: { description: "Bread" }, body: {}, state: "refused", tries: 0, at: 1, replaces: [], maybe: false };
      await store.putWaiting(row as unknown as Waiting);
      // Somebody else's, from this browser: not mine to send, so it stops nothing.
      await store.putWaiting({ ...row, id: "b", owner: 77, memberId: 77 } as unknown as Waiting);
      await load();
      open(layout);
      expect(await screen.findByText("1 expense is waiting to be sent. Send or delete it first.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Leave group" })).toBeDisabled();
    } finally {
      await clearDevice();
      setStoreForTests(null);
    }
  });

  test("test_the_last_account_is_told_why_it_cannot_leave", async () => {
    open(layout, { "POST /groups/1/leave": () => ({ status: 409, json: { code: "last_account", detail: "x" } }) });
    fireEvent.click(await screen.findByRole("button", { name: "Leave group" }));
    fireEvent.click(within(screen.getByRole(role)).getByRole("button", { name: "Leave group" }));
    expect(await screen.findByText(/Nobody else in this group has an account/)).toBeInTheDocument();
  });

  test("test_a_guest_sees_no_replace_link", async () => {
    open(layout, {}, null);
    expect(await screen.findByText("Copy link")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Replace link" })).toBeNull();
  });
});

// ---- 076: the card about paused rules ----

describe("the card about paused rules", () => {
  const rule = (id: number, description: string) => ({ id, description, member: 3, needs_change: true });
  const show = (group: GroupDetail, path = "/g/1/expenses") =>
    render(
      <MemoryRouter initialEntries={[path]}>
        <PausedRulesCard group={group} />
      </MemoryRouter>,
    );
  test("test_every_paused_rule_is_named", () => {
    show({ ...after, paused_rules: [rule(1, "Rent"), rule(2, "Internet")] });
    expect(screen.getByRole("region", { name: "Paused recurring expenses" })).toHaveTextContent("Rent and Internet are paused: Gil no longer has access.");
    expect(screen.getByRole("link", { name: "Open Recurring" })).toHaveAttribute("href", "/g/1/recurring");
  });
  test("test_a_rule_that_only_waits_for_resume_says_still_paused_and_the_recurring_tab_has_no_link_to_itself", () => {
    show({ ...before, paused_rules: [{ ...rule(1, "Rent"), needs_change: false }] }, "/g/1/recurring");
    expect(screen.getByRole("region")).toHaveTextContent("Rent is still paused since Gil's access ended.");
    expect(screen.queryByRole("link")).toBeNull();
  });
  test("test_nothing_paused_or_an_old_saved_answer_shows_nothing", () => {
    show({ ...before, paused_rules: [] });
    show(before);
    expect(screen.queryByRole("region")).toBeNull();
  });
});

// ---- keepThisDevice ----

function browserWith(sub: object | null) {
  const reg = { pushManager: { getSubscription: vi.fn(async () => sub) } };
  Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: { getRegistration: vi.fn(async () => reg) } });
  vi.stubGlobal("PushManager", function PushManager() {});
  vi.stubGlobal("Notification", { permission: "granted" });
}
const SUB = { endpoint: "https://fcm.googleapis.com/x", toJSON: () => ({ keys: { p256dh: "p", auth: "a" } }) };

test("test_this_browser_registers_again_only_if_it_had_push", async () => {
  const calls = mockApi({ "POST /push/subscriptions": () => ({ status: 201, json: {} }) });
  browserWith(null);
  await keepThisDevice({ push_public_key: "k" });
  expect(posts(calls)).toEqual([]);
  browserWith(SUB);
  await keepThisDevice({ push_public_key: null });
  await keepThisDevice(undefined);
  expect(posts(calls)).toEqual([]);
  await keepThisDevice({ push_public_key: "k" });
  expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([{ endpoint: SUB.endpoint, keys: { p256dh: "p", auth: "a" } }]);
});

test("test_a_failed_registration_never_fails_the_sign_in", async () => {
  mockApi({ "POST /push/subscriptions": () => ({ status: 500, json: { code: "server_error" } }) });
  browserWith(SUB);
  await expect(keepThisDevice({ push_public_key: "k" })).resolves.toBeUndefined();
});
