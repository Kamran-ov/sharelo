import { fireEvent, render, screen } from "@testing-library/react";

import type { Filters } from "../../lib/expenseFilters";
import { tree } from "../testkit";
import FilterBar from "./FilterBar";

const members = [
  { id: 1, name: "Ann" },
  { id: 2, name: "Bea" },
];

function show(value: Filters = {}) {
  const onChange = vi.fn();
  const utils = render(<FilterBar value={value} onChange={onChange} tree={tree} members={members} />);
  return { onChange, ...utils };
}

afterEach(() => vi.useRealTimers());

test("test_each_filter_updates_the_filters_value", () => {
  const { onChange } = show({ q: "x" });
  fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-11-01" } });
  expect(onChange).toHaveBeenLastCalledWith({ q: "x", from: "2026-11-01" });
  fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-11-30" } });
  expect(onChange).toHaveBeenLastCalledWith({ q: "x", to: "2026-11-30" });
  fireEvent.change(screen.getByLabelText("Paid by"), { target: { value: "2" } });
  expect(onChange).toHaveBeenLastCalledWith({ q: "x", payer: 2 });
  const combo = screen.getByRole("combobox", { name: "Category filter" });
  fireEvent.change(combo, { target: { value: "groc" } });
  fireEvent.keyDown(combo, { key: "Enter" });
  expect(onChange).toHaveBeenLastCalledWith({ q: "x", category: 12 });
});

test("test_clear_all_resets_every_filter", () => {
  const { onChange } = show({ q: "x", from: "2026-11-01", to: "2026-11-30", category: 12, payer: 1, home: true });
  fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
  expect(onChange).toHaveBeenLastCalledWith({ home: true });
});

test("test_clear_all_hidden_when_nothing_set", () => {
  show({ home: true });
  expect(screen.queryByRole("button", { name: "Clear all" })).toBeNull();
});

test("test_filter_row_has_no_search_field", () => {
  // 059: the top-bar box is the one search box; the row has none of its own.
  show({ q: "pizza" });
  expect(screen.queryByRole("searchbox")).toBeNull();
  expect(screen.queryByLabelText("Search")).toBeNull();
});

test("test_clear_all_shows_for_a_search_alone_and_clears_it", () => {
  const { onChange } = show({ q: "x" });
  fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
  expect(onChange).toHaveBeenLastCalledWith({ home: undefined });
});
