import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";

import App from "../App";
import { WIDTH_KEY } from "./Sidebar";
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

// 059 — the resizable sidebar, through the real shell (the variable lives on its root).

function setViewport(w: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, value: w });
}

async function shellAt(viewport = 1440) {
  setWidth(1440);
  setViewport(viewport);
  renderApp("/g/1/expenses");
  await screen.findByRole("navigation", { name: "Sidebar" });
  return { shell: screen.getByTestId("desktop-shell"), handle: screen.getByRole("separator", { name: "Resize sidebar" }) };
}

const shellWidth = () => screen.getByTestId("desktop-shell").style.getPropertyValue("--sidebar-width");

describe("059 sidebar width", () => {
  // jsdom has no PointerEvent: without one fireEvent builds a plain Event with no clientX/button.
  beforeEach(() => {
    if (!("PointerEvent" in window)) vi.stubGlobal("PointerEvent", MouseEvent);
  });
  afterEach(() => {
    window.localStorage.clear();
    document.body.classList.remove("select-none");
    setViewport(1024);
    vi.restoreAllMocks();
  });

  test("test_width_is_set_on_the_shell_root", async () => {
    window.localStorage.setItem(WIDTH_KEY, "320");
    const { shell } = await shellAt();
    expect(shell.style.getPropertyValue("--sidebar-width")).toBe("320px");
    expect(screen.getByRole("navigation", { name: "Sidebar" }).style.getPropertyValue("--sidebar-width")).toBe("");
  });

  test("test_dragging_the_handle_resizes_and_remembers_on_release", async () => {
    const { handle } = await shellAt();
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    fireEvent.pointerDown(handle, { button: 0, pointerId: 1, clientX: 248 });
    expect(document.body).toHaveClass("select-none");
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 300 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 400 });
    expect(shellWidth()).toBe("400px");
    expect(handle).toHaveAttribute("aria-valuenow", "400");
    expect(setItem.mock.calls.filter(([k]) => k === WIDTH_KEY)).toHaveLength(0);
    fireEvent.pointerUp(handle, { pointerId: 1, clientX: 400 });
    expect(setItem.mock.calls.filter(([k]) => k === WIDTH_KEY)).toEqual([[WIDTH_KEY, "400"]]);
    expect(document.body).not.toHaveClass("select-none");
  });

  test("test_a_cancelled_drag_ends_like_a_release", async () => {
    const { handle } = await shellAt();
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    fireEvent.pointerDown(handle, { button: 0, pointerId: 1, clientX: 248 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 348 });
    fireEvent.pointerCancel(handle, { pointerId: 1 });
    fireEvent.lostPointerCapture(handle, { pointerId: 1 });
    expect(setItem.mock.calls.filter(([k]) => k === WIDTH_KEY)).toEqual([[WIDTH_KEY, "348"]]);
    expect(document.body).not.toHaveClass("select-none");
    expect(shellWidth()).toBe("348px");
  });

  test("test_keyboard_resizes_the_sidebar", async () => {
    const { handle } = await shellAt();
    fireEvent.keyDown(handle, { key: "ArrowRight" });
    expect(handle).toHaveAttribute("aria-valuenow", "264");
    expect(window.localStorage.getItem(WIDTH_KEY)).toBe("264");
    fireEvent.keyDown(handle, { key: "ArrowLeft" });
    fireEvent.keyDown(handle, { key: "ArrowLeft" });
    expect(handle).toHaveAttribute("aria-valuenow", "232");
    fireEvent.keyDown(handle, { key: "Home" });
    expect(handle).toHaveAttribute("aria-valuenow", "200");
    fireEvent.keyDown(handle, { key: "End" });
    expect(handle).toHaveAttribute("aria-valuenow", "480");
    expect(shellWidth()).toBe("480px");
  });

  test("test_double_click_resets_to_the_default_width", async () => {
    window.localStorage.setItem(WIDTH_KEY, "400");
    const { handle } = await shellAt();
    expect(shellWidth()).toBe("400px");
    fireEvent.doubleClick(handle);
    expect(window.localStorage.getItem(WIDTH_KEY)).toBeNull();
    expect(shellWidth()).toBe("");
    expect(handle).toHaveAttribute("aria-valuenow", "248");
    fireEvent.keyDown(handle, { key: "End" });
    fireEvent.keyDown(handle, { key: "Enter" });
    expect(window.localStorage.getItem(WIDTH_KEY)).toBeNull();
  });

  test("test_narrow_window_caps_the_sidebar_without_forgetting", async () => {
    window.localStorage.setItem(WIDTH_KEY, "480");
    const { handle } = await shellAt(1024);
    expect(shellWidth()).toBe("264px");
    expect(handle).toHaveAttribute("aria-valuemax", "264");
    expect(handle).toHaveAttribute("aria-valuenow", "264");
    expect(window.localStorage.getItem(WIDTH_KEY)).toBe("480");
    act(() => {
      setViewport(1440);
      window.dispatchEvent(new Event("resize"));
    });
    expect(shellWidth()).toBe("480px");
    expect(handle).toHaveAttribute("aria-valuemax", "480");
  });
});
