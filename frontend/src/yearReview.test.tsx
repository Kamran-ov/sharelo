// Ticket 065: the pages around the model: URL, picker, share choice, print view, the way in.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Outlet, Route, Routes, useLocation } from "react-router-dom";

import type { GroupDetail } from "./api";
import DesktopInsights from "./desktop/screens/DesktopInsights";
import DesktopYearReview from "./desktop/screens/DesktopYearReview";
import { ROUTER_FUTURE } from "./lib/router";
import { REPORT } from "./lib/yearReview.fixture";
import Insights from "./pages/Insights";
import YearReview from "./pages/YearReview";

const member = (id: number, name: string, profile: number | null) => ({ id, display_name: name, profile_id: profile, is_guest: profile === null, status: "joined", color_slot: id });
const HOME = { id: 7, name: "Life", currency: "EUR", is_main: true, link_active: null, is_solo: false, my_member_id: 1, members: [member(1, "Ann", 11), member(2, "Bea", 12)] } as unknown as GroupDetail;
const ME = { authenticated: true, profile: { id: 11, main_group_id: 7 }, guest_memberships: [] };
const report = (over: object = {}) => ({ currency: "EUR", from: "2025-01-01", to: "2025-12-31", rows: [], total_cents: 0, projection_cents: null, per_month_cents: null, ...over });

let days = 61;
function mockApi(year: (path: string) => { status: number; body: unknown } = (path) => ({ status: 200, body: { ...REPORT, year: Number(/year=(\d+)/.exec(path)?.[1] ?? 2025) } })) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const path = url.replace(/^\/api/, "");
      calls.push(path);
      if (path === "/me") return new Response(JSON.stringify(ME));
      if (path.startsWith("/groups/7/") && path.includes("by=day")) return new Response(JSON.stringify(report({ from: "2025-01-01", to: "2025-03-02", days, per_day_cents: null, tallest: [] })));
      if (path.includes("/analytics/year/")) {
        const { status, body } = year(path);
        return new Response(JSON.stringify(body), { status });
      }
      if (path.startsWith("/categories/")) return new Response("[]");
      return new Response(JSON.stringify(report()));
    }),
  );
  return calls;
}

function Where() {
  const l = useLocation();
  return <output data-testid="url">{l.pathname + l.search}</output>;
}

function open(url: string, element: JSX.Element) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[url]} future={ROUTER_FUTURE}>
        <Where />
        <Routes>
          <Route path="/g/:id" element={<Outlet context={HOME} />}>
            <Route path="insights" element={element} />
            <Route path="insights/year" element={element} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  days = 61;
  window.localStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());

const LAYOUTS: [string, JSX.Element][] = [
  ["phone", <YearReview key="p" />],
  ["desktop", <DesktopYearReview key="d" />],
];

describe.each(LAYOUTS)("%s", (_name, page) => {
  test("year, person and scope live in the URL and reach the API", async () => {
    const calls = mockApi();
    open("/g/7/insights/year?scope=home&year=2024&person=12", page);
    expect(await screen.findByTestId("review-headline")).toHaveTextContent("Bea spent");
    expect(calls).toContain("/home/analytics/year/?year=2024&person=12");
    fireEvent.change(screen.getByRole("combobox", { name: "Year" }), { target: { value: "2023" } });
    await waitFor(() => expect(calls).toContain("/home/analytics/year/?year=2023&person=12"));
    fireEvent.click(within(screen.getByRole("group", { name: "Person" })).getByRole("button", { name: "Everyone" }));
    await waitFor(() => expect(calls).toContain("/home/analytics/year/?year=2023"));
    fireEvent.click(screen.getByRole("button", { name: "This group" }));
    await waitFor(() => expect(calls).toContain("/groups/7/analytics/year/?year=2023"));
    expect(screen.getByTestId("url")).toHaveTextContent("year=2023");
    expect(screen.queryByRole("group", { name: "Spent or paid" })).toBeNull();
  });

  test("Only percentages is chosen before anything is shared", async () => {
    mockApi();
    open("/g/7/insights/year?scope=home", page);
    await screen.findByTestId("review-headline");
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    expect(screen.getByRole("button", { name: "Only percentages" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "With amounts" })).toHaveAttribute("aria-pressed", "false");
  });

  test("a failed read offers Retry and is not an empty year", async () => {
    mockApi(() => ({ status: 500, body: {} }));
    open("/g/7/insights/year?scope=home", page);
    expect(await screen.findByText("Could not load the year in review.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  test("a short group is explained", async () => {
    mockApi(() => ({ status: 400, body: { code: "year_review_too_short", detail: "x" } }));
    open("/g/7/insights/year?scope=group", page);
    expect(await screen.findByTestId("review-too-short")).toBeInTheDocument();
  });
});

describe("print", () => {
  async function share(choice: string) {
    mockApi();
    open("/g/7/insights/year?scope=home", <YearReview />);
    await screen.findByTestId("review-headline");
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    fireEvent.click(screen.getByRole("button", { name: choice }));
    fireEvent.click(screen.getByRole("button", { name: "Print or save as PDF" }));
  }

  test("the print view and the page title are gone after afterprint", async () => {
    const print = vi.fn();
    vi.stubGlobal("print", print);
    document.title = "Sharelo";
    await share("Only percentages");
    expect(print).toHaveBeenCalledTimes(1);
    expect(document.title).toBe("Year in review 2025 – Home");
    expect(screen.getByTestId("review-print")).toHaveTextContent("Gift …");
    expect(screen.getByTestId("review-print").outerHTML).not.toContain("7,800.00");
    act(() => void window.dispatchEvent(new Event("afterprint")));
    expect(screen.queryByTestId("review-print")).toBeNull();
    expect(document.title).toBe("Sharelo");
  });

  test("with amounts the print view holds them", async () => {
    vi.stubGlobal("print", vi.fn());
    await share("With amounts");
    expect(screen.getByTestId("review-print")).toHaveTextContent("7,800.00");
  });

  test("a browser without print says so", async () => {
    vi.stubGlobal("print", undefined);
    await share("Only percentages");
    expect(screen.getByText(/Printing is not available here/)).toBeInTheDocument();
    expect(screen.queryByTestId("review-print")).toBeNull();
  });
});

describe.each([
  ["phone", <Insights key="p" />],
  ["desktop", <DesktopInsights key="d" />],
] as [string, JSX.Element][])("the way in on the %s", (_name, page) => {
  test("a group of 61 days has the link, with its year, scope and person but never Paid", async () => {
    mockApi();
    open("/g/7/insights?scope=group&view=year&period=2025&person=2&measure=paid", page);
    expect(await screen.findByTestId("year-review-link")).toHaveAttribute("href", "/g/7/insights/year?scope=group&year=2025&person=2");
  });

  test("a group of 60 days has none", async () => {
    days = 60;
    mockApi();
    open("/g/7/insights?scope=group&view=year&period=2025", page);
    await screen.findByTestId("period");
    expect(screen.queryByTestId("year-review-link")).toBeNull();
  });
});
