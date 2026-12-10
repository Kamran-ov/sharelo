import { fireEvent, screen } from "@testing-library/react";
import { createRef } from "react";
import { useLocation } from "react-router-dom";

import type { GroupSummary } from "../api";
import { renderWith } from "./testkit";
import TopBar, { searchTarget } from "./TopBar";

const groups = [
  { id: 1, name: "Home", currency: "EUR", is_main: true, link_active: null, is_solo: false },
  { id: 2, name: "Diary", currency: "EUR", is_main: false, link_active: true, is_solo: true },
  { id: 3, name: "Alps trip", currency: "CHF", is_main: false, link_active: true, is_solo: false },
] as GroupSummary[];

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function show(currentId: number | null, mainGroupId: number | null = 1, section: string | null = "expenses") {
  const onAdd = vi.fn();
  renderWith(
    <>
      <TopBar groups={groups} currentId={currentId} section={section} mainGroupId={mainGroupId} searchRef={createRef()} onAdd={onAdd} />
      <Where />
    </>,
    currentId ? `/g/${currentId}/${section}` : "/groups",
  );
  return onAdd;
}

test("test_search_enter_opens_results_in_the_group_list", () => {
  show(3);
  const box = screen.getByRole("searchbox", { name: "Search" });
  fireEvent.change(box, { target: { value: " pizza " } });
  fireEvent.submit(box.closest("form")!);
  expect(screen.getByTestId("where")).toHaveTextContent("/g/3/expenses?q=pizza");
});

test("test_search_outside_a_group_uses_home_of_the_main_group", () => {
  show(null, 1, null);
  const box = screen.getByRole("searchbox", { name: "Search" });
  fireEvent.change(box, { target: { value: "lamp" } });
  fireEvent.submit(box.closest("form")!);
  expect(screen.getByTestId("where")).toHaveTextContent("/g/1/expenses?home=1&q=lamp");
});

test("test_search_disabled_without_main_group", () => {
  show(null, null, null);
  expect(screen.getByRole("searchbox", { name: "Search" })).toBeDisabled();
  expect(searchTarget("x", null, null)).toBeNull();
  expect(searchTarget("x", 2, null)).toBe("/g/2/expenses?q=x");
});

test("test_top_bar_shows_group_currency_and_add_button", () => {
  const onAdd = show(3);
  expect(screen.getByTestId("group-currency")).toHaveTextContent("CHF");
  fireEvent.click(screen.getByRole("button", { name: "Add expense" }));
  expect(onAdd).toHaveBeenCalledTimes(1);
});

test("test_group_switcher_keyboard_navigation", () => {
  show(1, 1, "balances");
  const switcher = screen.getByRole("button", { name: /Switch group/ });
  fireEvent.keyDown(switcher, { key: "ArrowDown" });
  expect(screen.getByRole("listbox", { name: "Groups" })).toBeInTheDocument();
  expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["HomeEUR", "Alps tripCHF", "DiaryEUR"]);
  fireEvent.keyDown(switcher, { key: "ArrowDown" });
  fireEvent.keyDown(switcher, { key: "Enter" });
  expect(screen.getByTestId("where")).toHaveTextContent("/g/3/balances");
  expect(screen.queryByRole("listbox")).toBeNull();
});

test("test_switching_to_a_solo_group_from_balances_opens_expenses", () => {
  show(1, 1, "balances");
  const switcher = screen.getByRole("button", { name: /Switch group/ });
  fireEvent.keyDown(switcher, { key: "ArrowDown" });
  fireEvent.keyDown(switcher, { key: "ArrowUp" });
  fireEvent.keyDown(switcher, { key: "Enter" });
  expect(screen.getByTestId("where")).toHaveTextContent("/g/2/expenses");
});

test("test_group_switcher_escape_closes_without_navigating", () => {
  show(1);
  const switcher = screen.getByRole("button", { name: /Switch group/ });
  fireEvent.keyDown(switcher, { key: "Enter" });
  fireEvent.keyDown(switcher, { key: "Escape" });
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(screen.getByTestId("where")).toHaveTextContent("/g/1/expenses");
});
