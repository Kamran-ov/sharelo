import { act, fireEvent, screen } from "@testing-library/react";
import { createRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import type { GroupSummary } from "../api";
import { renderWith } from "./testkit";
import TopBar, { searchTarget } from "./TopBar";
import { SEARCH_DEBOUNCE_MS } from "./useUrlSearchText";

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

// 059 — on Expenses the top-bar box is the table's text filter (the URL `q`).

/** Navigates like the rest of the page would: a chip ✕ / Clear all (replace), a link (push), Back. */
function Outside() {
  const navigate = useNavigate();
  return (
    <>
      <button type="button" onClick={() => navigate("/g/1/expenses?category=12", { replace: true })}>
        clear-q
      </button>
      <button type="button" onClick={() => navigate("/g/1/expenses?q=b")}>
        push-b
      </button>
      <button type="button" onClick={() => navigate(-1)}>
        back
      </button>
    </>
  );
}

function showAt(path: string, section = "expenses") {
  renderWith(
    <>
      <TopBar groups={groups} currentId={1} section={section} mainGroupId={1} searchRef={createRef()} onAdd={() => {}} />
      <Where />
      <Outside />
    </>,
    path,
  );
  return screen.getByRole("searchbox", { name: "Search" }) as HTMLInputElement;
}

const where = () => screen.getByTestId("where").textContent;

afterEach(() => {
  vi.useRealTimers();
});

test("test_on_expenses_the_top_bar_writes_q_after_the_debounce", () => {
  vi.useFakeTimers();
  const box = showAt("/g/1/expenses?category=12&home=1&sort=-amount");
  fireEvent.change(box, { target: { value: "piz" } });
  fireEvent.change(box, { target: { value: "pizza" } });
  act(() => vi.advanceTimersByTime(SEARCH_DEBOUNCE_MS - 1));
  expect(where()).toBe("/g/1/expenses?category=12&home=1&sort=-amount");
  act(() => vi.advanceTimersByTime(1));
  expect(where()).toBe("/g/1/expenses?category=12&home=1&sort=-amount&q=pizza");
});

test("test_on_expenses_the_top_bar_shows_the_url_q", () => {
  const box = showAt("/g/1/expenses?q=rent&category=12");
  expect(box.value).toBe("rent");
  expect(box).toHaveAttribute("placeholder", "Filter these expenses  ( / )");
  fireEvent.click(screen.getByRole("button", { name: "clear-q" }));
  expect(box.value).toBe("");
});

test("test_typing_is_not_rewritten_by_the_url_echo", () => {
  vi.useFakeTimers();
  const box = showAt("/g/1/expenses");
  fireEvent.change(box, { target: { value: "pizza " } });
  act(() => vi.advanceTimersByTime(SEARCH_DEBOUNCE_MS));
  expect(where()).toBe("/g/1/expenses?q=pizza");
  // The URL echo (q=pizza) does not trim the box: the space the person typed stays.
  expect(box.value).toBe("pizza ");
  fireEvent.change(box, { target: { value: "pizza m" } });
  act(() => vi.advanceTimersByTime(SEARCH_DEBOUNCE_MS - 100));
  fireEvent.change(box, { target: { value: "pizza margherita" } });
  expect(box.value).toBe("pizza margherita");
  act(() => vi.advanceTimersByTime(SEARCH_DEBOUNCE_MS));
  expect(where()).toBe("/g/1/expenses?q=pizza+margherita");
  expect(box.value).toBe("pizza margherita");
});

test("test_back_navigation_updates_the_box", () => {
  const box = showAt("/g/1/expenses?q=a");
  expect(box.value).toBe("a");
  fireEvent.click(screen.getByRole("button", { name: "push-b" }));
  expect(box.value).toBe("b");
  fireEvent.click(screen.getByRole("button", { name: "back" }));
  expect(where()).toBe("/g/1/expenses?q=a");
  expect(box.value).toBe("a");
});

test("test_on_expenses_enter_and_escape_write_at_once", () => {
  const box = showAt("/g/1/expenses?category=12");
  fireEvent.change(box, { target: { value: "rent" } });
  fireEvent.submit(box.closest("form")!);
  expect(where()).toBe("/g/1/expenses?category=12&q=rent");
  fireEvent.keyDown(box, { key: "Escape" });
  expect(where()).toBe("/g/1/expenses?category=12");
  expect(box.value).toBe("");
});

test("test_elsewhere_enter_still_opens_the_expense_search", () => {
  vi.useFakeTimers();
  const box = showAt("/g/1/insights", "insights");
  expect(box).toHaveAttribute("placeholder", "Search expenses  ( / )");
  fireEvent.change(box, { target: { value: "lamp" } });
  act(() => vi.advanceTimersByTime(SEARCH_DEBOUNCE_MS * 2));
  expect(where()).toBe("/g/1/insights");
  fireEvent.submit(box.closest("form")!);
  expect(where()).toBe("/g/1/expenses?q=lamp");
});
