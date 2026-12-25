import { screen, waitFor } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router-dom";

import { mockApi, renderWith } from "../desktop/testkit";
import AddShortcut from "../pages/AddShortcut";
import { forgetGroup, lastGroup, rememberGroup, shortcutGroup } from "./lastGroup";

const g = (id: number, is_main = false) => ({ id, is_main });

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

test("test_shortcut_goes_to_the_last_group_then_the_main_one_then_the_first", () => {
  expect(shortcutGroup([g(1, true), g(2)], 2)?.id).toBe(2);
  expect(shortcutGroup([g(3), g(1, true)], 9)?.id).toBe(1); // 9 was left since
  expect(shortcutGroup([g(3), g(4)], null)?.id).toBe(3);
  expect(shortcutGroup([], 2)).toBeUndefined();
});

test("test_last_group_is_remembered_and_forgotten", () => {
  expect(lastGroup()).toBeNull();
  rememberGroup(5);
  expect(lastGroup()).toBe(5);
  forgetGroup();
  expect(lastGroup()).toBeNull();
  localStorage.setItem("sharelo.lastGroup", "5; drop");
  expect(lastGroup()).toBeNull();
});

function Where() {
  const l = useLocation();
  return <output data-testid="at">{`${l.pathname} ${JSON.stringify(l.state)}`}</output>;
}

const open = () =>
  renderWith(
    <Routes>
      <Route path="/add" element={<AddShortcut />} />
      <Route path="*" element={<Where />} />
    </Routes>,
    "/add",
  );

test("test_add_opens_the_form_of_the_last_group", async () => {
  rememberGroup(2);
  mockApi({ "GET /groups/": () => ({ json: [g(1, true), g(2)] }) });
  open();
  expect(await screen.findByTestId("at")).toHaveTextContent('/g/2/expenses {"addExpense":true}');
});

test("test_add_without_a_group_leads_to_groups", async () => {
  mockApi({ "GET /groups/": () => ({ json: [] }) });
  open();
  expect(await screen.findByTestId("at")).toHaveTextContent("/groups null");
});

test("test_add_offers_retry_when_the_groups_do_not_load", async () => {
  mockApi({ "GET /groups/": () => ({ status: 500, json: { code: "server_error" } }) });
  open();
  expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByTestId("at")).toBeNull());
});
