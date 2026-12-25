// Ticket 067: Replace link and End access in both settings layouts, and keepThisDevice.
import { QueryClientProvider, QueryClient, useQuery } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Outlet, Route, Routes } from "react-router-dom";

import { api, type GroupDetail } from "./api";
import { makeGroup, mockApi, type Routes as Canned } from "./desktop/testkit";
import { MembersSection } from "./desktop/settings/MembersSection";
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

  test("test_a_guest_sees_no_replace_link", async () => {
    open(layout, {}, null);
    expect(await screen.findByText("Copy link")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Replace link" })).toBeNull();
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
