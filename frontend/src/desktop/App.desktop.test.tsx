import { screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";

import App from "../App";
import { resetWidth, setWidth } from "./testing";
import { makeGroup, mockApi, renderWith, type Routes } from "./testkit";

const ME = {
  authenticated: true,
  profile: { id: 1, email: "ann@example.com", display_name: "Ann", main_group_id: 1, email_verified: true },
  guest_memberships: [],
  guest_refused: false,
  google_enabled: false,
  registration_open: true,
  can_register: true,
  email_enabled: false,
  push_public_key: null,
  time_zone: "Europe/Rome",
  version: null,
};

const routes: Routes = {
  "GET /me": () => ({ json: ME }),
  "GET /groups/": () => ({ json: [{ id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false }] }),
  "GET /groups/1/": () => ({ json: makeGroup() }),
  "GET /groups/1/balances/": () => ({ json: { currency: "EUR", members: [], transfers: [] } }),
  "GET /groups/1/settlements/": () => ({ json: [] }),
  "GET /groups/1/expenses/": () => ({ json: { count: 0, page: 1, month_totals: {}, results: [] } }),
};

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function renderApp(path: string) {
  mockApi(routes);
  return renderWith(
    <>
      <App />
      <Where />
    </>,
    path,
  );
}

afterEach(() => {
  resetWidth();
  vi.unstubAllGlobals();
});

// KEY (vitest half; the e2e half is e2e/phone-shell.spec.ts): the desktop shell must never show
// at phone width.
test("test_phone_width_renders_the_phone_shell_not_the_desktop_one", async () => {
  setWidth(390);
  const { container } = renderApp("/g/1/expenses");
  expect(await screen.findByRole("navigation", { name: "Group" })).toBeInTheDocument();
  expect(screen.queryByRole("navigation", { name: "Sidebar" })).toBeNull();
  expect(screen.queryByTestId("desktop-shell")).toBeNull();
  expect(container.querySelector("[data-layout]")).toHaveClass("max-w-[480px]");
});

test("test_desktop_width_renders_sidebar_and_top_bar_without_bottom_nav", async () => {
  setWidth(1440);
  const { container } = renderApp("/g/1/expenses");
  expect(await screen.findByRole("navigation", { name: "Sidebar" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Add expense" })).toBeInTheDocument();
  expect(screen.getByRole("searchbox", { name: "Search" })).toBeInTheDocument();
  await screen.findByTestId("desktop-group");
  expect(screen.queryByRole("navigation", { name: "Group" })).toBeNull();
  expect(container.querySelector("[data-layout]")).not.toHaveClass("max-w-[480px]");
});

test("test_resize_keeps_the_current_route", async () => {
  setWidth(1440);
  renderApp("/g/1/balances");
  await screen.findByTestId("desktop-group");
  expect(screen.getByTestId("where")).toHaveTextContent("/g/1/balances");
  setWidth(390);
  expect(await screen.findByRole("navigation", { name: "Group" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Balances" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByTestId("where")).toHaveTextContent("/g/1/balances");
  setWidth(1440);
  await waitFor(() => expect(screen.queryByRole("navigation", { name: "Group" })).toBeNull());
  expect(screen.getByRole("navigation", { name: "Sidebar" })).toBeInTheDocument();
  expect(screen.getByTestId("where")).toHaveTextContent("/g/1/balances");
});
